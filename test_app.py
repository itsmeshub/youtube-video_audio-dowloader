import asyncio
import functools
import http.server
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient


def test():
    with tempfile.TemporaryDirectory() as folder:
        os.environ["AE_DATA"] = folder
        import server as a

        path = Path(folder)
        src = path / "sample.webm"
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "anoisesrc=color=pink:duration=2",
                "-c:a",
                "libopus",
                str(src),
            ],
            check=True,
        )
        srv = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(http.server.SimpleHTTPRequestHandler, directory=folder),
        )
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = "https://youtu.be/abcdefghijk"

        def local(u, stream=None):
            return [
                a.sys.executable,
                "-m",
                "yt_dlp",
                "--ignore-config",
                f"http://127.0.0.1:{srv.server_port}/sample.webm",
            ]

        def post(f="Original"):
            r = c.post("/api/download/start", json={"url": url, "format": f})
            assert r.status_code == 202, r.text
            return r.json()["id"]

        def finish(id):
            for _ in range(500):
                j = c.get("/api/download/status/" + id).json()
                if j["stage"] in a.terminal:
                    return j
                time.sleep(0.1)
            raise TimeoutError

        with (
            TestClient(a.app, base_url="http://localhost") as c,
            patch.object(a, "yt", local),
        ):
            assert c.put("/api/settings", json={"directory": folder}).is_success
            for bad in [
                "https://youtube.com.evil/watch?v=abcdefghijk",
                "file:///abc",
                "http://localhost",
                "https://youtu.be/../../aaa",
            ]:
                assert c.post("/api/video/info", json={"url": bad}).status_code == 422
            r = c.post("/api/video/info", json={"url": url})
            assert r.is_success, r.text
            for f in [
                "Original",
                "Original",
                "MP3",
                "WAV",
                "M4A",
                "AAC",
                "OPUS",
                "FLAC",
            ]:
                id = post(f)
                j = finish(id)
                print(f, j, flush=True)
                assert j["stage"] == "Ready" and j["bytes"] > 0
                audio = c.get("/api/download/file/" + id).content
                if f == "Original":
                    assert audio == src.read_bytes()
                if f == "MP3":
                    assert j["codec"] == "mp3"
                if f == "WAV":
                    assert j["codec"] == "pcm_s16le"
                assert "Ready" in c.get("/api/download/progress/" + id).text
            rows = c.get("/api/history").json()
            assert len({x["name"] for x in rows}) == 8
            c.delete("/api/history/" + id)
            assert len(a.history()) == 7
            c.delete("/api/history")
            assert not a.history()

            async def slow(*args):
                await asyncio.sleep(60)

            with patch.object(a, "fetch", slow):
                id = post()
                for _ in range(200):
                    if a.jobs[id]["stage"] == "Downloading audio":
                        break
                    time.sleep(0.1)
                assert (
                    c.post("/api/download/cancel/" + id).json()["stage"] == "Cancelled"
                )
            with patch.object(a.shutil, "which", return_value=None):
                assert "FFmpeg" in finish(post())["error"]
            srv.shutdown()
            srv.server_close()
            assert finish(post())["stage"] == "Failed"
            assert not list(path.glob(".ae-*"))
        print("PASS")


if __name__ == "__main__":
    test()
