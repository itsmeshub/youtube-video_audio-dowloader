"""Offline transport, continuation, integrity and recovery checks."""

import asyncio
import hashlib
import http.server
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from fastapi.testclient import TestClient


def run(root):
    os.environ["AE_DATA"] = str(root / "db")
    import server as a

    folder = root / "downloads"
    src = root / "test.webm"
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "anoisesrc=d=65",
            "-b:a",
            "160k",
            "-c:a",
            "libopus",
            src,
        ],
        check=True,
    )
    size = src.stat().st_size
    log = []
    fail = [False]
    deny = [False]
    drop = [False]

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            path = root / self.path.split("?")[0].lstrip("/")
            if path.parent != root or not path.is_file():
                return self.send_error(404)
            total = path.stat().st_size
            start = int(
                self.headers.get("Range", "bytes=0-").split("=")[1].split("-")[0]
            )
            log.append((path.name, start))
            if fail[0] and path == src:
                fail[0] = False
                return self.send_error(403, "expired")
            if deny[0]:
                start = 0
            self.send_response(206 if start else 200)
            if start:
                self.send_header("Content-Range", f"bytes {start}-{total - 1}/{total}")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header(
                "Content-Type",
                "application/vnd.apple.mpegurl"
                if path.suffix == ".m3u8"
                else "video/webm",
            )
            self.send_header("Content-Length", str(total - start))
            self.end_headers()
            try:
                with path.open("rb") as f:
                    f.seek(start)
                    while b := f.read(16384):
                        self.wfile.write(b)
                        if drop[0] and path == src and f.tell() > 250000:
                            drop[0] = False
                            self.close_connection = True
                            return
                        time.sleep(0.025 if path == src else 0.01)
            except OSError:
                pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}/"
    url = "https://youtu.be/abcdefghijk"
    versions = []

    async def meta(link):
        versions.append(len(versions) + 1)
        return {
            "title": "Transport",
            "channel": "Test",
            "duration": 65,
            "thumbnail": "/icon.svg",
            "formats": [{"format_id": "audio", "ext": "webm", "filesize": size}],
            "videos": [],
        }

    def local(link, stream=None):
        return [
            sys.executable,
            "-m",
            "yt_dlp",
            "--ignore-config",
            "--retries",
            "0",
            "--no-playlist",
            base + "test.webm?v=" + str(len(versions)),
        ]

    a.metadata = meta
    a.yt = local

    def client():
        return TestClient(a.app, base_url="http://localhost")

    def wait(c, key, pred):
        start = time.monotonic()
        while time.monotonic() - start < 40:
            j = c.get("/api/download/status/" + key).json()
            if pred(j):
                return j
            if j["stage"] == "Failed":
                raise AssertionError(j)
            time.sleep(0.1)
        raise AssertionError(j)

    def begin(c):
        r = c.post("/api/download/start", json={"url": url})
        assert r.status_code == 202, r.text
        return r.json()["id"]

    with client() as c:
        assert c.put(
            "/api/settings", json={"directory": str(folder), "bandwidth": 512}
        ).is_success
        k = begin(c)
        wait(c, k, lambda j: j.get("bytes", 0) > 120000)
        r = c.post("/api/download/manage/pause/" + k).json()
        assert r["stage"] == "Paused", r
        part = next(a.partial(k).glob("*.part"))
        offset = part.stat().st_size
        time.sleep(0.35)
        assert 0 < offset < size and part.stat().st_size == offset
        print("Saved", offset, "of", size, flush=True)
    a.jobs.clear()
    with client() as c:
        assert c.get("/api/download/jobs").json()[0]["stage"] == "Paused"
        start = time.monotonic()
        c.post("/api/download/manage/resume/" + k)
        wait(c, k, lambda j: j["stage"] == "Ready")
        elapsed = time.monotonic() - start
        assert ("test.webm", offset) in log, log
        assert elapsed >= (size - offset) / 524288 * 0.8
        one = c.get("/api/download/file/" + k, headers={"Range": "bytes=0-65535"})
        two = c.get("/api/download/file/" + k, headers={"Range": "bytes=65536-"})
        assert (
            one.status_code == two.status_code == 206
            and one.headers["accept-ranges"] == "bytes"
        )
        assert two.headers["content-range"] == f"bytes 65536-{size - 1}/{size}"
        assert (
            hashlib.sha256(one.content + two.content).digest()
            == hashlib.sha256(src.read_bytes()).digest()
        )
        print(
            "Range + SHA256 PASS. Capped resume seconds", round(elapsed, 2), flush=True
        )
        c.put("/api/settings", json={"directory": str(folder), "fragments": 4})
        fail[0] = True
        k = begin(c)
        wait(c, k, lambda j: j["state"] == "RECONNECTING")
        j = wait(c, k, lambda j: j["stage"] == "Ready")
        assert j["fragments"] == 1 and j["attempt"] == 1
        assert c.get("/api/download/file/" + k).content == src.read_bytes()
        print("403 recovery PASS", flush=True)
        k = begin(c)
        wait(c, k, lambda j: j.get("bytes", 0) > 100000)
    a.jobs.clear()
    with client() as c:
        wait(c, k, lambda j: j["stage"] == "Ready")
        assert c.get("/api/download/file/" + k).content == src.read_bytes()
        print("Active restart PASS", flush=True)
        drop[0] = True
        log.clear()
        key = begin(c)
        wait(c, key, lambda x: x["stage"] == "Ready")
        assert any(n > 0 for _, n in log), log
        assert c.get("/api/download/file/" + key).content == src.read_bytes()
        print("Mid-transfer disconnect PASS", log, flush=True)
        large = folder / "sparse.webm"
        with large.open("wb") as stream:
            stream.seek(2**31 + 25)
            stream.write(b"tail")
        with a.db() as db:
            db.execute(
                "INSERT INTO history(id,folder,name,size,mode) VALUES(?,?,?,?,?)",
                ("sparse", str(folder), large.name, large.stat().st_size, "Video"),
            )
        response = c.get("/api/download/file/sparse", headers={"Range": "bytes=-4"})
        assert response.status_code == 206 and response.content == b"tail"
        print("Large offset PASS", flush=True)
        key = begin(c)
        wait(c, key, lambda x: x.get("bytes", 0) > 100000)
        c.post("/api/download/manage/pause/" + key)
        deny[0] = True
        c.post("/api/download/manage/resume/" + key)
        ready = wait(c, key, lambda x: x["stage"] == "Ready")
        assert "restart" in ready.get("notice", "").lower(), ready
        assert c.get("/api/download/file/" + key).content == src.read_bytes()
        print("Range ignored fallback PASS", flush=True)
        deny[0] = False
        key = begin(c)
        wait(c, key, lambda x: x.get("bytes", 0) > 100000)
        c.post("/api/download/manage/pause/" + key)
        stamp = a.partial(key) / "identity.json"
        stamp.write_text("{}")
        c.post("/api/download/manage/resume/" + key)
        state = wait(c, key, lambda x: x["stage"] == "Failed")
        assert "changed" in state["error"]
        c.post("/api/download/manage/remove/" + key)
        assert not a.partial(key).exists()
        print("Changed identity rejected PASS", flush=True)
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=24:duration=16",
            "-c:v",
            "libx264",
            "-g",
            "24",
            "-f",
            "hls",
            "-hls_time",
            "1",
            "-hls_list_size",
            "0",
            root / "seg.m3u8",
        ],
        check=True,
    )
    target = root / "frags"
    target.mkdir()

    def hls(link, stream=None):
        return [
            sys.executable,
            "-c",
            "from downloader import install_checkpoint; install_checkpoint();import yt_dlp;yt_dlp.main()",
            "--ignore-config",
            "--downloader",
            "native",
            "--fixup",
            "never",
            "--hls-use-mpegts",
            base + "seg.m3u8",
        ]

    a.yt = hls

    async def fragments():
        metrics = {}
        for count in (1, 4):
            d = target / str(count)
            d.mkdir()
            j = {"fragments": count}
            start = time.monotonic()
            f = await a.fetch(url, d, j)
            elapsed = time.monotonic() - start
            metrics[count] = f.read_bytes()
            print(
                count,
                "fragment workers",
                len(metrics[count]),
                "bytes",
                round(elapsed, 3),
                "s",
                round(len(metrics[count]) / elapsed / 1024, 1),
                "KiB/s",
                flush=True,
            )
        assert metrics[1] == metrics[4]
        t = asyncio.create_task(a.fetch(url, target, {"fragments": 1}))
        for _ in range(600):
            if any(p.stat().st_size > 70000 for p in target.glob("source.*.part")):
                break
            if t.done():
                await t
                raise AssertionError("Too fast")
            await asyncio.sleep(0.025)
        t.cancel()
        await asyncio.gather(t, return_exceptions=True)
        assert list(target.glob("*.ytdl.ae"))
        log.clear()
        f = await a.fetch(url, target, {"fragments": 4})
        assert f.read_bytes() == metrics[1] and ("seg0.ts", 0) not in log, log
        print("HLS continuation exact PASS", flush=True)

    asyncio.run(fragments())
    srv.shutdown()
    srv.server_close()
    print("PASS")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=".") as folder:
        run(Path(folder))
