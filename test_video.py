import asyncio
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from downloader import allowed, public

url = "https://youtu.be/abcdefghijk"


def fixture(folder):
    os.environ["AE_DATA"] = str(folder)
    import server as a

    def make(name, *args):
        subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", *args, folder / name],
            check=True,
        )

    make("sound.webm", "anoisesrc=duration=2", "-c:a", "libopus")
    make("v.mp4", "testsrc2=size=320x180:rate=25:duration=2", "-c:v", "libx264")
    make(
        "w.webm",
        "testsrc2=size=320x180:rate=25:duration=2",
        "-c:v",
        "libvpx-vp9",
        "-deadline",
        "realtime",
    )

    def desc(id, codec):
        return {
            "format_id": id,
            "vcodec": codec,
            "height": 180,
            "width": 320,
            "fps": 25,
            "dynamic_range": "SDR",
            "ext": id.split(".")[1],
            "acodec": "none",
            "filesize": (folder / id).stat().st_size,
        }

    formats = [
        desc("v.mp4", "avc1"),
        desc("w.webm", "vp9"),
        {
            "format_id": "sound.webm",
            "vcodec": "none",
            "acodec": "opus",
            "ext": "webm",
            "filesize": (folder / "sound.webm").stat().st_size,
        },
    ]

    async def meta(link):
        videos, audio = a.choices(formats)
        return {
            "videos": videos,
            "formats": audio,
            "duration": 2,
            "title": "Synthetic test",
            "channel": "Fixture",
            "thumbnail": "/icon.svg",
        }

    async def fetch(link, tmp, j, stream="bestaudio", prefix="source"):
        src = folder / ("sound.webm" if stream == "bestaudio" else stream)
        dest = tmp / (prefix + src.suffix)

        if "fail" in link and not (folder / "failed").exists():
            (folder / "failed").touch()
            raise a.Problem("Interrupted fixture")
        with src.open("rb") as r, dest.open("wb") as w:
            while block := r.read(8192):
                w.write(block)
                a.progress(j, f"AE|{w.tell()}|{src.stat().st_size}|0|0|0")
                if "slow" in link:
                    await asyncio.sleep(10)
                if "browser" in sys.argv:
                    await asyncio.sleep(0.15)
        return dest

    a.metadata = meta
    a.fetch = fetch
    return a, formats


def main(folder):
    with sqlite3.connect(folder / "local.db") as db:
        db.execute(
            "CREATE TABLE history(id TEXT PRIMARY KEY,title,url,thumbnail,format,size,date,status,folder,name,codec,bitrate)"
        )
        db.execute("INSERT INTO history(id,codec) VALUES('old','opus')")
    db.close()
    a, formats = fixture(folder)
    assert a.history()[0]["acodec"] == "opus"
    if "browser" in sys.argv:
        import uvicorn

        a.origins.append("http://127.0.0.1:8766")
        a.save(a.Settings(directory=str(folder)))
        with a.db() as db:
            db.execute("DELETE FROM history")
        server = uvicorn.Server(uvicorn.Config(a.app, host="127.0.0.1", port=8766))

        async def watch():
            while not Path("work/stop-fixture").exists():
                await asyncio.sleep(0.3)
            server.should_exit = True

        async def serve():
            await asyncio.gather(server.serve(), watch())

        asyncio.run(serve())
        return
    from media import Problem, reserve, select, verify

    for h in (
        "youtube.com/watch?v=",
        "youtu.be/",
        "music.youtube.com/watch?v=",
        "www.youtube.com/shorts/",
        "youtube.com/live/",
    ):
        assert a.normalize("https://" + h + "abcdefghijk") == a.normalize(url)
    for host in ("localhost", "example.org", "youtube.com.bad", "127.0.0.1"):
        assert not allowed(host)
    for ip in ("127.0.0.1", "169.254.169.254", "::1", "192.168.1.2"):
        assert not public(ip)
    assert a.clean("CON") == "_CON" and "/" not in a.clean("../x")
    try:
        a.Settings(directory=str(folder / ".." / "x"))
        assert False
    except ValueError:
        pass
    with patch("shutil.disk_usage", return_value=type("Disk", (), {"free": 0})):
        try:
            reserve(folder, [])
            assert False
        except Problem:
            pass
    videos, _ = a.choices(
        [dict(formats[0], height=h, format_id=str(h)) for h in (1080, 1440, 2160, 4320)]
    )
    assert [x["height"] for x in videos] == [4320, 2160, 1440, 1080]
    assert (
        select(
            {"videos": videos, "formats": []}, a.Download(url=url, mode="Video Only")
        )[0]["height"]
        == 4320
    )
    try:
        verify({"streams": []}, a.Download(url=url), {})
        assert False
    except Problem:
        pass
    with TestClient(a.app, base_url="http://localhost") as c:
        c.put("/api/settings", json={"directory": str(folder), "limit": 2})
        for fmt, stream, mode in [
            ("MP4", "v.mp4", "Video"),
            ("WebM", "w.webm", "Video"),
            ("MKV", "v.mp4", "Video"),
            ("Original", "v.mp4", "Video Only"),
            ("WebM", "v.mp4", "Video"),
        ]:
            req = {"url": url, "mode": mode, "container": fmt, "stream": stream}
            key = c.post("/api/download/start", json=req).json()["id"]
            for _ in range(150):
                j = c.get("/api/download/status/" + key).json()
                if j["stage"] in a.terminal:
                    break
                time.sleep(0.1)
            print(fmt, mode, j.get("error", j["stage"]))
            if fmt == "WebM" and stream == "v.mp4":
                assert j["stage"] == "Failed"
                continue
            assert (
                j["stage"] == "Ready"
                and j["resolution"] == 180
                and j["fps"] == 25
                and "folder" not in j
            )
            assert bool(j["acodec"]) == (mode == "Video")
            assert (
                c.get(
                    "/api/download/file/" + key, headers={"Range": "bytes=0-10"}
                ).status_code
                == 206
            )
        with patch.dict(os.environ, AE_RATE="0"):
            assert c.post("/api/video/info", json={"url": url}).status_code == 429
        assert c.get("/api/ready").is_success
        assert not list(folder.glob(".ae-*"))
        assert c.post("/api/download/start", content=b"x" * 9000).status_code == 413
        assert (
            c.post(
                "/api/download/start",
                json={"url": url},
                headers={"Origin": "https://invalid.example"},
            ).status_code
            == 403
        )
        slow = {"url": "https://youtu.be/slow1234567", "mode": "Video"}
        one = c.post("/api/download/start", json=slow).json()["id"]
        assert c.post("/api/download/start", json=slow).status_code == 409
        two = c.post("/api/download/start", json={**slow, "mode": "Video Only"}).json()[
            "id"
        ]
        time.sleep(0.15)
        assert len(a.tasks) == 2
        for k in (one, two):
            assert c.post("/api/download/cancel/" + k).json()["stage"] == "Cancelled"

        async def corrupt(link, tmp, j, *args):
            src = tmp / "visual.mp4"
            src.write_bytes(b"bad stream")
            return src

        with patch.object(a, "fetch", corrupt):
            key = c.post(
                "/api/download/start", json={"url": url, "mode": "Video Only"}
            ).json()["id"]
            for _ in range(50):
                if a.jobs[key]["stage"] in a.terminal:
                    break
                time.sleep(0.1)
            assert a.jobs[key]["stage"] == "Failed"
        assert not list(folder.glob(".ae-*"))
    with a.db() as db:
        db.execute(
            """INSERT INTO queue VALUES('lost','local','{}','{"stage":"Downloading video"}',0,1,0)"""
        )
    a.claim()
    with a.db() as db:
        assert (
            "interrupted"
            in db.execute("SELECT state FROM queue WHERE id='lost'").fetchone()[0]
        )
    a.MAX = 2**20
    a.prod = True
    a.age = 1
    with TestClient(a.app, base_url="https://localhost") as c:
        c.get("/api/settings")
        cookie = c.cookies.get("ae")
        key = c.post("/api/download/start", json={"url": url, "mode": "Video"}).json()[
            "id"
        ]
        c.cookies.clear()
        for route in ("status", "file", "progress"):
            assert c.get("/api/download/" + route + "/" + key).status_code == 404
        assert c.post("/api/download/cancel/" + key).status_code == 404
        assert not c.get("/api/history").json()
        assert not c.get("/api/download/jobs").json()
        for op in ("pause", "resume", "remove", "retry"):
            assert c.post("/api/download/manage/" + op + "/" + key).status_code == 404
        c.cookies.clear()
        c.cookies.set("ae", cookie)
        for _ in range(120):
            j = c.get("/api/download/status/" + key).json()
            if j.get("stage") in a.terminal:
                break
            time.sleep(0.1)
        assert j.get("stage") == "Ready", j
        time.sleep(1.1)
        a.expire()
        assert c.get("/api/download/file/" + key).status_code == 404
    print("PASS")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=".") as d:
        main(Path(d))
