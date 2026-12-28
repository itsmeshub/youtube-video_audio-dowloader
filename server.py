import asyncio
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from media import (
    DURATION,
    MAX,
    TIME,
    Problem,
    choices,
    ff_progress,
    merge,
    reserve,
    verify,
)

prod = os.getenv("AE_MODE") == "production"
owner = ContextVar("owner", default="local")
domain = os.getenv("AE_DOMAIN", "localhost")
limit = int(os.getenv("AE_WORKERS", "2"))
age = int(os.getenv("AE_TTL", "86400" if prod else "0"))
if prod and age <= 0:
    raise ValueError("Production requires positive expiration")
rates = {}
cache = {}
root = Path(__file__).resolve().parent
data = Path(os.getenv("AE_DATA", root / "data"))
data.mkdir(exist_ok=True, parents=True)


@contextmanager
def db():
    c = sqlite3.connect(data / "local.db")
    c.row_factory = sqlite3.Row
    try:
        with c:
            yield c
    finally:
        c.close()


with db() as c:
    c.executescript("""CREATE TABLE IF NOT EXISTS history(id TEXT PRIMARY KEY,title,url,thumbnail,format,size,date,status,folder,name,codec,bitrate);
    CREATE TABLE IF NOT EXISTS prefs(value);""")
    cols = {r[1] for r in c.execute("pragma table_info(history)")}
    for k, t in {
        "mode": "TEXT DEFAULT 'Audio'",
        "resolution": "INTEGER",
        "fps": "REAL",
        "vcodec": "TEXT",
        "acodec": "TEXT",
        "owner": "TEXT DEFAULT 'local'",
    }.items():
        if k not in cols:
            c.execute(f"ALTER TABLE history ADD COLUMN {k} {t}")
    c.execute("UPDATE history SET acodec=codec WHERE mode='Audio' AND acodec IS NULL")
    c.execute(
        "CREATE TABLE IF NOT EXISTS queue(id TEXT PRIMARY KEY,owner TEXT,payload TEXT,state TEXT,updated REAL,active INTEGER,cancel INTEGER DEFAULT 0)"
    )
    c.execute(
        "CREATE TABLE IF NOT EXISTS files(id TEXT PRIMARY KEY,path TEXT,expires REAL,stamp INTEGER)"
    )
Format = Literal["Original", "MP3", "WAV", "M4A", "AAC", "FLAC", "OPUS"]


class Options(BaseModel):
    format: Format = "Original"
    bitrate: Literal[128, 192, 256, 320] = 192
    depth: Literal[16, 24] = 16
    rate: Literal[0, 44100, 48000] = 0


class Settings(Options):
    directory: str = os.getenv(
        "AE_DOWNLOADS", str(Path.home() / "Downloads" / "AudioExtract")
    )
    theme: Literal["dark", "light"] = "dark"
    limit: int = Field(1, ge=1, le=5)
    fragments: Literal[1, 4, 8, 16] = 16
    bandwidth: int = Field(0, ge=0, le=1000000)
    retries: int = Field(3, ge=0, le=8)
    resume: bool = True
    priority: Literal["Low", "Normal", "High"] = "Normal"
    cleanup: bool = True
    auto: bool = False
    naming: Literal["Title", "Title + ID", "Channel + Title"] = "Title"

    @field_validator("directory")
    @classmethod
    def local(cls, v):
        if (
            (os.name == "nt" and v.startswith(("/", chr(92))))
            or not Path(v).is_absolute()
            or v.startswith(("\\", "//"))
            or ".." in Path(v).parts
            or ":" in v[2:]
        ):
            raise ValueError("Choose an absolute local folder")
        resolved = Path(v).resolve()
        if os.name == "nt" and str(resolved).startswith(chr(92)):
            raise ValueError("Local drive required")
        return str(resolved)


def normalize(s):
    try:
        u = urlsplit(s.strip())
        host = u.netloc.lower()
        if u.scheme not in ("https", "http"):
            raise ValueError()
        if host in ("youtu.be", "www.youtu.be"):
            key = u.path[1:]
        elif host in (
            "youtube.com",
            "www.youtube.com",
            "music.youtube.com",
            "m.youtube.com",
        ):
            if u.path == "/watch":
                key = parse_qs(u.query).get("v", [""])[0]
            elif u.path.startswith(("/shorts/", "/live/", "/embed/")):
                key = u.path.split("/", 2)[2]
            else:
                raise ValueError()
        else:
            raise ValueError()
        if re.fullmatch("[a-zA-Z0-9_-]{11}", key):
            return "https://www.youtube.com/watch?v=" + key
    except ValueError:
        pass
    raise ValueError("Enter a supported YouTube video URL.")


class Video(BaseModel):
    url: str = Field(max_length=2048)

    @field_validator("url")
    @classmethod
    def valid(cls, v):
        normalize(v)
        return v


class Download(Video, Options):
    mode: Literal["Video", "Audio", "Video Only"] = "Audio"
    stream: str = Field("best", pattern=r"^[a-zA-Z0-9_.-]{1,80}$")
    container: Literal["Original", "MP4", "WebM", "MKV"] = "Original"


class Job(BaseModel):
    model_config = {"extra": "allow"}
    id: str
    stage: str


class Media(BaseModel):
    title: str
    channel: str
    thumbnail: str
    duration: float | None
    formats: list[dict]
    videos: list[dict]


app = FastAPI(
    title="AudioExtract",
    version="2.1.0",
    docs_url=None if prod else "/docs",
    redoc_url=None,
    openapi_url=None if prod else "/openapi.json",
)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return JSONResponse(
        {
            "detail": "Check the YouTube link and options."
            if "settings" not in request.url.path
            else "Check the folder and settings."
        },
        422,
    )


origins = [f"http://{h}:{p}" for h in ("localhost", "127.0.0.1") for p in (5173, 8765)]
if prod:
    origins = ["https://" + domain]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type"],
)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", domain]
)


@app.middleware("http")
async def guard(r: Request, next):
    if (
        r.headers.get("origin") not in [None, *origins]
        or r.headers.get("sec-fetch-site") == "cross-site"
    ):
        return JSONResponse({"detail": "Local requests only"}, 403)
    if not r.headers.get("content-length", "0").isdigit():
        return JSONResponse({"detail": "Invalid length"}, 400)
    if (
        r.headers.get("transfer-encoding")
        or int(r.headers.get("content-length", 0)) > 8192
    ):
        return JSONResponse({"detail": "Request too large"}, 413)
    cookie = r.cookies.get("ae", "")
    if not re.fullmatch("[0-9a-f]{64}", cookie):
        cookie = secrets.token_hex(32)
    owner.set(hashlib.sha256(cookie.encode()).hexdigest() if prod else "local")
    if r.method in ("POST", "DELETE", "PUT"):
        addr = r.headers.get("x-real-ip", "proxy") if prod else "local"
        key = (addr, int(time.time() / 60))
        rates[key] = rates.get(key, 0) + 1
        if rates[key] > int(os.getenv("AE_RATE", "60" if prod else "500")):
            return JSONResponse({"detail": "Try again in a minute."}, 429)
        if len(rates) > 1000:
            for old in list(rates):
                if old[1] < key[1]:
                    rates.pop(old)
    response = await next(r)
    if prod and cookie != r.cookies.get("ae"):
        response.set_cookie(
            "ae", cookie, secure=True, httponly=True, samesite="strict", max_age=2592000
        )
    response.headers.update(
        {
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
            "Cache-Control": "private, no-store",
        }
    )
    return response


@app.get("/api/ready")
def ready():
    if not all(health()["tools"].values()):
        raise HTTPException(503, "Missing tools")
    with db() as c:
        c.execute("SELECT 1")
    return {"ready": True, "version": "2.1.0"}


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "version": "2.1.0",
        "tools": {x: bool(shutil.which(x)) for x in ("ffmpeg", "ffprobe", "node")},
    }


@app.get("/api/settings")
def settings():
    if prod:
        return Settings(limit=min(5, limit), fragments=4).model_dump() | {
            "directory": "",
            "managed": True,
        }
    with db() as c:
        row = c.execute("SELECT value FROM prefs").fetchone()
    return Settings.model_validate_json(row[0]) if row else Settings()


@app.put("/api/settings")
def save(s: Settings):
    if prod:
        raise HTTPException(403, "Managed settings")
    try:
        folder = Path(s.directory)
        if folder.resolve() != folder:
            raise OSError("Changed folder")
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=folder):
            pass
    except OSError:
        raise HTTPException(400, "Choose a writable local folder.")
    with db() as c:
        c.execute("DELETE FROM prefs")
        c.execute("INSERT INTO prefs VALUES(?)", (s.model_dump_json(),))
    return s


def history(id=None):
    with db() as c:
        rows = c.execute(
            "SELECT * FROM history WHERE owner=? AND (? IS NULL OR id=?) ORDER BY date DESC",
            (owner.get(), id, id),
        )
        return [dict(r) for r in rows]


@app.get("/api/history")
def listing():
    return [safe(x) for x in history()]


def safe(row):
    return {k: v for k, v in row.items() if k not in ("folder", "owner")}


@app.delete("/api/history")
@app.delete("/api/history/{id}")
async def remove(id: str | None = None):
    with db() as c:
        c.execute(
            "DELETE FROM history WHERE owner=? AND (? IS NULL OR id=?)",
            (owner.get(), id, id),
        )
    with db() as c:
        c.execute(
            "DELETE FROM queue WHERE owner=? AND active=2 AND json_extract(state,'$.stage')='Ready' AND (? IS NULL OR id=?)",
            (owner.get(), id, id),
        )
    for key, j in list(jobs.items()):
        if (
            owners.get(key) == owner.get()
            and j["stage"] == "Ready"
            and id in (None, key)
        ):
            jobs.pop(key)
    return {"ok": True}


@app.get("/api/download/file/{id}")
def file(id: str, preview: bool = False):
    rows = history(id)
    if rows:
        r = rows[0]
        folder = Path(r["folder"])
        path = (folder / r["name"]).resolve()
        if (
            path.parent == folder
            and path.is_file()
            and path.stat().st_size == r["size"]
            and path.suffix
            in (
                ".mp3",
                ".wav",
                ".webm",
                ".opus",
                ".flac",
                ".mp4",
                ".mkv",
                ".m4a",
                ".aac",
                ".ogg",
            )
        ):
            return FileResponse(
                path,
                filename=path.name,
                content_disposition_type="inline" if preview else "attachment",
                media_type=(
                    "video/"
                    + {"mkv": "x-matroska"}.get(path.suffix[1:], path.suffix[1:])
                )
                if r["mode"] != "Audio"
                else "audio/"
                + {"mp3": "mpeg", "m4a": "mp4", "opus": "ogg"}.get(
                    path.suffix[1:], path.suffix[1:]
                ),
            )
    raise HTTPException(404, "File moved or deleted.")


failure = "YouTube did not return playable audio. Check your network and public video access, then run update-downloader.bat."


class Network(Problem):
    pass


async def run(*args, timeout=180, on_line=None):
    if args[0] in ("ffmpeg", "ffprobe"):
        # Only local files may be opened by the media parsers.
        original = args
        args = []
        for x in original:
            if x == "-i":
                args += ["-protocol_whitelist", "file,pipe"]
            args.append(x)
        if args[0] == "ffprobe":
            args[1:1] = ["-protocol_whitelist", "file,pipe"]
        elif isinstance(args[-1], Path):
            args[-1:-1] = ["-fs", str(MAX + 1)]
    p = await asyncio.create_subprocess_exec(
        *map(str, args),
        stdout=-1,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        limit=16777216,
        start_new_session=os.name != "nt",
    )

    async def diagnostics():
        buf = b""
        while block := await p.stderr.read(4096):
            buf = (buf + block)[-8192:]
        return buf.decode(errors="replace").lower()

    reader = asyncio.create_task(diagnostics())
    try:
        async with asyncio.timeout(timeout):
            if on_line:
                async for line in p.stdout:
                    on_line(line.decode("utf8", "replace").strip())
                await p.wait()
                out = b""
            else:
                out = await p.stdout.read()
                await p.wait()
            errors = await reader
            if on_line and any(
                msg in errors
                for msg in (
                    "unable to resume",
                    "unable to continue",
                    "does not support resuming",
                    "can't resume",
                    "can't resume",
                )
            ):
                on_line("unable to resume")
            if p.returncode:
                if args[0] == sys.executable:
                    if any(
                        x in errors
                        for x in (
                            "429",
                            "403",
                            "502",
                            "503",
                            "504",
                            "timed out",
                            "connection",
                            "network",
                            "temporar",
                            "incomplete",
                            "resolve",
                            "expired",
                            "remote end",
                            "bytes read",
                            "bytes, expected",
                            "content too short",
                            "did not get any data",
                            "bytes of",
                            "reset by peer",
                            "http error 5",
                        )
                    ):
                        raise Network(
                            "Server rate limit (429)"
                            if "429" in errors
                            else "Network interrupted or media link expired."
                        )
                    raise Problem(failure)
                raise Problem(
                    "Media verification or conversion failed. Check disk space and FFmpeg."
                )
            return out
    except TimeoutError:
        raise Network("Request timed out. Check your connection.")
    finally:
        if p.returncode is None:
            try:
                if os.name != "nt":
                    os.killpg(p.pid, signal.SIGKILL)
                elif args[0] == sys.executable:
                    killer = await asyncio.create_subprocess_exec(
                        "taskkill", "/PID", str(p.pid), "/T", "/F", stdout=-3, stderr=-3
                    )
                    await killer.wait()
                    if p.returncode is None:
                        p.kill()
                else:
                    p.kill()
            except ProcessLookupError:
                pass
            while await p.stdout.read(65536):
                pass
            await asyncio.gather(reader, return_exceptions=True)
            await p.wait()
        if not reader.done():
            reader.cancel()


def yt(url, stream=None):
    return [
        sys.executable,
        root / "downloader.py",
        "--ignore-config",
        "--encoding",
        "utf-8",
        "--no-playlist",
        "--js-runtimes",
        "node",
        "--socket-timeout",
        "15",
        "--retries",
        "0",
        "--max-filesize",
        str(MAX),
        *(["-f", stream] if stream else []),
        normalize(url),
    ]


async def metadata(url):
    key = normalize(url)
    if key in cache and cache[key][0] > time.time():
        return cache[key][1]
    v = json.loads(await run(*yt(url), "-J", "--skip-download", timeout=90))
    if v.get("is_live") or v.get("has_drm"):
        raise Problem("Live or protected media is unavailable.")
    if (v.get("duration") or 0) > DURATION or (prod and not v.get("duration")):
        raise Problem("Duration unavailable or above the server limit.")
    videos, formats = await asyncio.to_thread(choices, v["formats"])
    result = {
        "title": v["title"],
        "channel": v.get("channel") or v.get("uploader") or "",
        "duration": v.get("duration"),
        "thumbnail": "https://i.ytimg.com/vi/" + key[-11:] + "/hqdefault.jpg",
        "formats": formats,
        "videos": videos,
    }
    if len(cache) >= 64:
        cache.pop(next(iter(cache)))
    cache[key] = (time.time() + int(os.getenv("AE_CACHE", "90")), result)
    return result


info_slots = asyncio.Semaphore(3)


@app.post("/api/media/info", response_model=Media)
@app.post("/api/media/formats", response_model=Media)
@app.post("/api/video/info", response_model=Media)
async def info(v: Video):
    try:
        async with info_slots:
            return await metadata(v.url)
    except (Problem, ValueError, KeyError) as e:
        raise HTTPException(502, str(e) if isinstance(e, Problem) else failure)


def clean(s):
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", s)[:110].strip(" .") or "Audio"
    while len(s.encode("utf8")) > 192:
        s = s[:-1]
    return (
        "_" + s
        if re.match(r"^(CON|NUL|PRN|AUX|COM\d|LPT\d)(\.|$)", s, re.IGNORECASE)
        else s
    )


def conversion(o):
    return {
        "MP3": ["-c:a", "libmp3lame", "-b:a", f"{o.bitrate}k"],
        "WAV": ["-c:a", f"pcm_s{o.depth}le"] + (["-ar", str(o.rate)] if o.rate else []),
        "M4A": ["-c:a", "aac", "-b:a", "192k"],
        "AAC": ["-c:a", "aac", "-b:a", "192k", "-f", "adts"],
        "FLAC": ["-c:a", "flac"],
        "OPUS": ["-c:a", "libopus", "-b:a", "160k"],
    }[o.format]


jobs = {}
tasks = {}
terminal = {"Ready", "Cancelled", "Failed"}


def progress(j, line):
    if "unable to resume" in line.lower() or "unable to continue" in line.lower():
        j["notice"] = "Server does not support resume. Restarting this stream."
    if not line.startswith("AE|"):
        return

    def num(v):
        try:
            return float(v)
        except ValueError:
            return 0

    got, total, est, speed, eta = map(num, line.split("|")[1:])
    if got + j.get("prior", 0) > MAX:
        raise Problem("Download size limit reached.")
    if got and got < j.get("resumeFrom", 0):
        j["notice"] = (
            "Server did not continue at the saved offset. This stream restarted."
        )
        j["resumeFrom"] = 0
    if j.get("resumeFrom", 0) > 0 and got >= j["resumeFrom"]:
        j.update(notice="Continuing from saved data.", resumeFrom=0)
    j.update(
        total=total or est,
        bytes=got,
        speed=speed,
        eta=eta,
        percent=min(100, 100 * got / (total or est)) if total or est else None,
    )


def checkpoint(tmp, prefix):
    for meta in tmp.glob(prefix + ".*.ytdl.ae"):
        original = Path(str(meta)[:-3])
        part = original.with_suffix(".part")
        stored = json.loads(meta.read_text())
        if not part.exists():
            continue
        if part.stat().st_size < stored["length"]:
            raise Problem("Partial file damaged. Remove this job and fetch again.")
        with part.open("r+b") as f:
            f.truncate(stored["length"])
        original.write_text(stored["state"])


async def fetch(url, tmp, j, stream="bestaudio", prefix="source"):
    # A completed stream was atomically renamed by yt-dlp. Its identity was checked by worker.
    for existing in tmp.glob(prefix + ".*"):
        if (
            existing.suffix
            in (".mp4", ".webm", ".m4a", ".opus", ".mkv", ".mp3", ".ogg")
            and existing.is_file()
        ):
            return existing
    checkpoint(tmp, prefix)
    amount = sum(
        x.stat().st_size for x in tmp.glob(prefix + ".*.part") if "-Frag" not in x.name
    )
    j.update(resumeFrom=amount, bytes=amount, speed=0, eta=0, percent=None, total=None)
    j.pop("notice", None)
    if amount:
        j["notice"] = (
            "Trying to continue saved bytes. The source may require a restart."
        )
    count = j.get("fragments", 4)
    rate = j.get("bandwidth", 0)
    if rate:
        count = 1
    options = [
        "--continue",
        "--part",
        "--concurrent-fragments",
        str(count),
        "--fragment-retries",
        "1",
        "--progress-delta",
        "0.2",
    ]
    if rate:
        options += ["--limit-rate", str(rate * 1024)]
    template = "AE|" + "|".join(
        "%(progress." + k + ")s"
        for k in [
            "downloaded_bytes",
            "total_bytes",
            "total_bytes_estimate",
            "speed",
            "eta",
        ]
    )
    await run(
        *yt(url, stream),
        *options,
        "--newline",
        "--progress-template",
        template,
        "-o",
        str(tmp).replace("%", "%%") + f"/{prefix}.%(ext)s",
        timeout=TIME,
        on_line=lambda x: progress(j, x),
    )
    return next(
        p
        for p in tmp.glob(prefix + ".*")
        if p.suffix in (".m4a", ".webm", ".opus", ".ogg", ".mp3", ".mp4", ".mkv")
    )


async def worker(j, o, s):
    try:
        j.update(stage="Validating URL")
        normalize(o.url)
        j.update(stage="Fetching metadata")
        if not all(shutil.which(t) for t in ("ffmpeg", "ffprobe")):
            raise Problem("Install FFmpeg and FFprobe and restart.")
        async with info_slots:
            v = await metadata(o.url)
        j.update(
            stage="Preparing streams",
            title=v["title"],
            thumbnail=v["thumbnail"],
            prior=0,
        )
        from media import select

        if o.mode == "Audio":
            selected = v["formats"][:1]
        else:
            video, audio, _ = select(v, o)
            selected = [f for f in (video, audio) if f]
        stamp = {
            "id": normalize(o.url),
            "duration": v.get("duration"),
            "tracks": [
                [
                    f.get(k)
                    for k in (
                        "format_id",
                        "acodec",
                        "vcodec",
                        "height",
                        "width",
                        "fps",
                        "ext",
                        "filesize",
                        "language",
                        "protocol",
                    )
                ]
                for f in selected
            ],
        }
        tmp = partial(j["id"])
        tmp.mkdir(parents=True, exist_ok=True)
        mark = tmp / "identity.json"
        if mark.exists() and json.loads(mark.read_text()) != stamp:
            raise Problem(
                "Source changed. Saved parts were not combined. Cancel or remove this job and fetch again."
            )
        if not mark.exists():
            pending = tmp / "identity.new"
            pending.write_text(json.dumps(stamp))
            pending.replace(mark)
        for leftover in tmp.glob("converted.*"):
            leftover.unlink()
        reserve(tmp, selected)
        folder = Path(s.directory)
        if folder.resolve() != folder:
            raise OSError("Changed folder")
        folder.mkdir(parents=True, exist_ok=True)
        if o.mode == "Audio":
            reserve(folder, v["formats"][:1])
        if prod and shutil.disk_usage(folder).free < 2 * MAX * limit:
            raise Problem("Server storage reserve reached.")
        with tempfile.TemporaryDirectory(dir=folder, prefix=".ae-") as d:
            # Persistent streams are separate from the atomic final file staging directory.
            (Path(d) / "ae-owned").touch()
            if o.mode != "Audio":
                result = await merge(o, v, j, tmp, fetch, run, o.url)
            else:
                j.update(stage="Downloading audio")
                src = await fetch(
                    o.url, tmp, j, selected[0]["format_id"] if selected else "bestaudio"
                )
                result = src
                if o.format != "Original":
                    j.update(stage="Converting audio")
                    result = tmp / ("converted." + o.format.lower())
                    await run(
                        "ffmpeg",
                        "-nostdin",
                        "-progress",
                        "pipe:1",
                        "-i",
                        src,
                        "-vn",
                        "-map_metadata",
                        "0",
                        "-metadata",
                        "title=" + v["title"],
                        "-metadata",
                        "artist=" + v["channel"],
                        *conversion(o),
                        result,
                        timeout=TIME,
                        on_line=lambda line: ff_progress(j, line, v["duration"]),
                    )
            j.pop("processing", None)
            j.update(stage="Verifying output")
            if result.stat().st_size > MAX:
                raise Problem("Output exceeds file limit.")
            probe = json.loads(
                await run(
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_streams",
                    "-show_format",
                    "-of",
                    "json",
                    result,
                )
            )
            extra = verify(probe, o, v)
            track = probe["streams"][0]
            await run(
                "ffmpeg",
                "-nostdin",
                "-xerror",
                "-v",
                "error",
                "-i",
                result,
                "-map",
                "0",
                "-c",
                "copy",
                "-f",
                "null",
                "-",
                timeout=TIME,
            )
            title = v["title"]
            stem = clean(
                (v["channel"] + " - " if s.naming.startswith("Channel") else "") + title
            )
            if s.naming.endswith("ID"):
                stem += " " + normalize(o.url)[-11:]
            if result.stat().st_dev != folder.stat().st_dev:
                staged = Path(d) / ("converted" + result.suffix)
                with result.open("rb") as reader, staged.open("wb") as writer:
                    while chunk := reader.read(1024**2):
                        writer.write(chunk)
                        await asyncio.sleep(0)
                result = staged
            for n in range(10000):
                dest = folder / (stem + (f" ({n})" if n else "") + result.suffix)
                try:
                    dest.touch(exist_ok=False)
                except FileExistsError:
                    continue
                try:
                    result.replace(dest)
                except (
                    OSError,
                    ValueError,
                    LookupError,
                    TypeError,
                    RuntimeError,
                    ArithmeticError,
                    sqlite3.Error,
                    subprocess.SubprocessError,
                ):
                    dest.unlink(missing_ok=True)
                    raise
                break
            else:
                raise Problem("Too many duplicate filenames.")
            row = {
                "id": j["id"],
                "title": title,
                "url": o.url,
                "thumbnail": v["thumbnail"],
                "format": j["format"],
                "size": dest.stat().st_size,
                "date": datetime.now(UTC).isoformat(),
                "status": "Ready",
                "folder": str(folder),
                "name": dest.name,
                "codec": track["codec_name"],
                "bitrate": round(
                    int(track.get("bit_rate") or probe["format"].get("bit_rate") or 0)
                    / 1000
                ),
            }
            row.update(**extra, owner=owner.get())
            with db() as c:
                c.execute(
                    "INSERT INTO history ("
                    + ",".join(row)
                    + ") VALUES("
                    + ",".join("?" * len(row))
                    + ")",
                    tuple(row.values()),
                )
                if age:
                    c.execute(
                        "INSERT INTO files VALUES(?,?,?,?)",
                        (
                            j["id"],
                            str(dest),
                            time.time() + age,
                            dest.stat().st_mtime_ns,
                        ),
                    )
        if (
            "restarted" not in j.get("notice", "").lower()
            and "restart" not in j.get("notice", "").lower()
        ):
            j.pop("notice", None)
        j.update(stage="Ready", **safe(row))
    except asyncio.CancelledError:
        j.update(stage="Cancelled")
    except Network:
        raise
    except Problem as e:
        j.update(stage="Failed", error=str(e))
    except (
        OSError,
        ValueError,
        LookupError,
        TypeError,
        RuntimeError,
        ArithmeticError,
        sqlite3.Error,
        subprocess.SubprocessError,
    ):
        logging.getLogger(__name__).error(
            json.dumps({"event": "job_error", "id": j["id"]})
        )
        j.update(
            stage="Failed",
            error="Cannot complete media. Check disk space, folder permissions and downloader updates.",
        )


owners = {}


def expire():
    with db() as c:
        for row in c.execute(
            "SELECT * FROM files WHERE expires<?", (time.time(),)
        ).fetchall():
            p = Path(row["path"])
            if (
                p.is_file()
                and p.resolve() == p
                and p.stat().st_mtime_ns == row["stamp"]
            ):
                p.unlink()
            for table in ("files", "history", "queue"):
                c.execute(f"DELETE FROM {table} WHERE id=?", (row["id"],))
            jobs.pop(row["id"], None)
        cutoff = time.time() - (age if prod else 604800)
        for row in c.execute(
            "SELECT id FROM queue WHERE (active=2 OR (active=3 AND ?)) AND updated<?",
            (prod, cutoff),
        ).fetchall():
            purge(row[0])
            jobs.pop(row[0], None)
            c.execute("DELETE FROM queue WHERE id=?", (row[0],))


async def execute(j, o, s):
    try:
        async with asyncio.timeout(TIME):
            for attempt in range(s.retries + 1):
                if attempt or (partial(j["id"]) / "identity.json").exists():
                    cache.pop(normalize(o.url), None)
                try:
                    await worker(j, o, s)
                    break
                except Network as e:
                    if attempt >= s.retries:
                        j.update(
                            stage="Failed",
                            error=str(e) + " Retry to continue saved data.",
                        )
                        break
                    delay = max(60 if "429" in str(e) else 1, min(60, 2**attempt))
                    j.update(
                        stage="Reconnecting",
                        speed=0,
                        eta=0,
                        attempt=attempt + 1,
                        fragments={16: 8, 8: 4, 4: 1, 1: 1}[j["fragments"]],
                        notice=f"{e} Retrying in {delay}s.",
                    )
                    await asyncio.sleep(delay)
        if j["stage"] == "Cancelled" and not asyncio.current_task().cancelling():
            j.update(stage="Failed", error="Job timed out.")
    except TimeoutError:
        j.update(stage="Failed", error="Job timed out.")


def phase(j):
    stage = j["stage"]
    return {
        "Queued": "QUEUED",
        "Ready": "COMPLETED",
        "Cancelled": "CANCELLED",
        "Failed": "FAILED",
        "Paused": "PAUSED",
        "Pausing": "PAUSING",
        "Reconnecting": "RECONNECTING",
        "Verifying output": "VERIFYING",
        "Packaging video": "MERGING",
        "Merging streams": "MERGING",
    }.get(
        stage,
        "DOWNLOADING"
        if stage.startswith("Downloading")
        else "CONVERTING"
        if stage.startswith("Converting")
        else "FETCHING",
    )


def view(j):
    result = dict(j, state=phase(j))
    if j["stage"] == "Ready":
        result.update(percent=100, total=j.get("size"), bytes=j.get("size"))
    return result


def partial(key):
    if not re.fullmatch("[0-9a-f]{32}", key):
        raise ValueError("Invalid job")
    d = data.resolve() / "partials" / key
    if d.resolve() != d:
        raise Problem("Unsafe staging folder")
    return d


def purge(key):
    if re.fullmatch("[0-9a-f]{32}", key):
        shutil.rmtree(partial(key), ignore_errors=True)


def recover(c, local=False):
    for row in c.execute(
        "SELECT * FROM queue WHERE active=1 AND (updated<? OR ?)",
        (time.time() - 120, local),
    ).fetchall():
        j = json.loads(row["state"])
        if not j.get("id"):
            j.update(stage="Failed", error="Worker interrupted. Retry this job.")
            flag = 2
        elif c.execute("SELECT 1 FROM history WHERE id=?", (row["id"],)).fetchone():
            j.update(stage="Ready")
            flag = 2
        elif row["cancel"] == 1:
            j.update(stage="Cancelled")
            purge(row["id"])
            flag = 2
        else:
            auto = (prod or settings().resume) and row["cancel"] != 2
            flag = 0 if auto else 3
            j.update(
                stage="Queued" if auto else "Paused",
                speed=0,
                notice="Interrupted job recovered. Checking the original streams.",
            )
        c.execute(
            "UPDATE queue SET active=?,state=?,cancel=0 WHERE id=?",
            (flag, json.dumps(j), row["id"]),
        )


def claim():
    maximum = limit if prod else settings().limit
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        recover(c)
        if (
            c.execute("SELECT count(*) FROM queue WHERE active=1").fetchone()[0]
            >= maximum
        ):
            return
        r = c.execute(
            """SELECT * FROM queue q WHERE active=0 AND (SELECT count(*) FROM queue a WHERE a.owner=q.owner AND a.active=1)<? ORDER BY json_extract(state,'$.rank') DESC,updated LIMIT 1""",
            (max(1, maximum - 1) if prod else maximum,),
        ).fetchone()
        if r:
            c.execute(
                "UPDATE queue SET active=1,updated=? WHERE id=?", (time.time(), r["id"])
            )
        return r


def dispatch():
    while r := claim():
        key = r["id"]
        jobs[key] = json.loads(r["state"])
        owners[key] = r["owner"]
        tasks[key] = asyncio.create_task(process(r))


async def process(row):
    key = row["id"]
    owner.set(row["owner"])
    j = jobs[key]
    s = (
        Settings(
            directory=str((data / "media" / row["owner"] / key).resolve()),
            fragments=4,
            bandwidth=int(os.getenv("AE_KBPS", "0")),
        )
        if prod
        else settings()
    )
    o = Download.model_validate_json(row["payload"])
    j.update(
        fragments=s.fragments if not s.bandwidth else 1,
        bandwidth=s.bandwidth,
        attempt=0,
    )
    child = asyncio.create_task(execute(j, o, s))
    try:
        while not child.done():
            with db() as c:
                c.execute(
                    "UPDATE queue SET state=?,updated=? WHERE id=?",
                    (json.dumps(j), time.time(), key),
                )
                command = c.execute(
                    "SELECT cancel FROM queue WHERE id=?", (key,)
                ).fetchone()[0]
            if command and not child.cancelling():
                if command == 1 or phase(j) in pausable:
                    if command == 2:
                        j.update(stage="Pausing")
                    child.cancel()
                else:
                    with db() as c:
                        c.execute("UPDATE queue SET cancel=0 WHERE id=?", (key,))
            await asyncio.wait([child], timeout=0.25)
        if not child.cancelled():
            await child
    except asyncio.CancelledError:
        child.cancel()
        await asyncio.gather(child, return_exceptions=True)
        if j["stage"] != "Ready":
            j.update(stage="Cancelled")
    except (OSError, RuntimeError, ValueError, sqlite3.Error, Problem):
        j.update(stage="Failed", error="Transfer interrupted. Retry the download.")
    finally:
        if not child.done():
            child.cancel()
            await asyncio.gather(child, return_exceptions=True)
        with db() as c:
            command = c.execute(
                "SELECT cancel FROM queue WHERE id=?", (key,)
            ).fetchone()[0]
            if j["stage"] != "Ready":
                if command == 1:
                    j.update(stage="Cancelled")
                elif command == 2 and (
                    j["stage"] in ("Cancelled", "Pausing") or phase(j) in pausable
                ):
                    j.update(stage="Paused")
                elif stopping and j["stage"] != "Failed":
                    j.update(stage="Queued" if s.resume else "Paused")
                elif j["stage"] not in terminal:
                    j.update(stage="Cancelled")
            j.update(speed=0, eta=0)
            flag = {"Paused": 3, "Queued": 0}.get(j["stage"], 2)
            c.execute(
                "UPDATE queue SET active=?,state=?,cancel=0,updated=? WHERE id=?",
                (flag, json.dumps(j), time.time(), key),
            )
        if j["stage"] in ("Ready", "Cancelled"):
            purge(key)
        tasks.pop(key, None)
        if prod:
            jobs.pop(key, None)
        owners.pop(key, None)


pausable = {"QUEUED", "DOWNLOADING", "RECONNECTING"}
stopping = False


async def maintain():
    last = 0
    while True:
        try:
            if time.time() - last > 60:
                await asyncio.to_thread(expire)
                last = time.time()
            if not stopping:
                dispatch()
        except (OSError, ValueError, sqlite3.Error, Problem):
            logging.getLogger(__name__).error('{"event":"maintenance_error"}')
        await asyncio.sleep(0.35)


@app.on_event("startup")
async def startup():
    global stopping
    stopping = False
    if not prod:
        with db() as c:
            recover(c, True)
    app.state.loop = asyncio.create_task(maintain())


async def halt():
    global stopping
    stopping = True
    app.state.loop.cancel()
    await asyncio.sleep(0)
    for t in list(tasks.values()):
        t.cancel()
    await asyncio.gather(*list(tasks.values()), return_exceptions=True)


@app.on_event("shutdown")
async def shutdown():
    await halt()


@app.post("/api/download/start", status_code=202, response_model=Job)
async def start(o: Download):
    key = uuid.uuid4().hex
    priority = "Normal" if prod else settings().priority
    j = {
        "id": key,
        "stage": "Queued",
        "mode": o.mode,
        "format": o.format if o.mode == "Audio" else o.container,
        "url": o.url,
        "rank": ["Low", "Normal", "High"].index(priority),
        "priority": priority,
        "thumbnail": "https://i.ytimg.com/vi/"
        + normalize(o.url)[-11:]
        + "/hqdefault.jpg",
    }
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT count(*) FROM queue WHERE active!=2").fetchone()[
            0
        ] >= 30 or (
            prod
            and c.execute(
                "SELECT count(*) FROM queue WHERE owner=? AND active!=2", (owner.get(),)
            ).fetchone()[0]
            >= 4
        ):
            raise HTTPException(429, "Queue full")
        quota(c)
        duplicate(c, o)
        c.execute(
            "INSERT INTO queue VALUES(?,?,?,?,?,0,0)",
            (key, owner.get(), o.model_dump_json(), json.dumps(j), time.time()),
        )
    if not prod:
        dispatch()
    return view(j)


def quota(c, exclude=""):
    if not prod:
        return
    used = c.execute(
        "SELECT count(*) FROM files WHERE path LIKE ?",
        (str((data / "media" / owner.get()).resolve()) + os.sep + "%",),
    ).fetchone()[0]
    used += c.execute(
        "SELECT count(*) FROM queue WHERE owner=? AND id!=? AND (active!=2 OR json_extract(state,'$.stage')='Failed')",
        (owner.get(), exclude),
    ).fetchone()[0]
    if (used + 1) * MAX > int(os.getenv("AE_SESSION_BYTES", str(6 * MAX))):
        raise HTTPException(429, "Storage quota reached. Wait for file expiration.")


def duplicate(c, o, exclude=""):
    for r in c.execute(
        "SELECT payload FROM queue WHERE owner=? AND active!=2 AND id!=?",
        (owner.get(), exclude),
    ):
        other = Download.model_validate_json(r[0])
        if normalize(other.url) == normalize(o.url) and other.model_dump(
            exclude={"url"}
        ) == o.model_dump(exclude={"url"}):
            raise HTTPException(409, "Already queued")


def snapshot(row):
    key = row["id"]
    j = (
        jobs[key]
        if key in tasks and owners.get(key) == owner.get()
        else json.loads(row["state"])
    )
    return view(j)


@app.get("/api/download/jobs")
async def listing_jobs():
    with db() as c:
        return [
            snapshot(r)
            for r in c.execute(
                "SELECT * FROM queue WHERE owner=? ORDER BY rowid DESC", (owner.get(),)
            )
        ]


@app.get("/api/download/status/{id}", response_model=Job)
async def status(id: str):
    with db() as c:
        row = c.execute(
            "SELECT * FROM queue WHERE id=? AND owner=?", (id, owner.get())
        ).fetchone()
    if row:
        return snapshot(row)
    rows = history(id)
    if rows:
        return view(dict(stage="Ready", **safe(rows[0])))
    raise HTTPException(404, "Unknown job")


async def control(id, action):
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute(
            "SELECT * FROM queue WHERE id=? AND owner=?", (id, owner.get())
        ).fetchone()
        if not row:
            raise HTTPException(404, "Unknown job")
        j = snapshot(row)
        active = row["active"]
        if action == "remove":
            if active != 2:
                raise HTTPException(409, "Cancel first.")
            c.execute("DELETE FROM queue WHERE id=?", (id,))
            purge(id)
            jobs.pop(id, None)
            return {"ok": True}
        if action in ("retry", "resume"):
            if j["stage"] not in (
                ("Failed", "Cancelled") if action == "retry" else ("Paused",)
            ):
                raise HTTPException(409, "Job is not resumable yet.")
            if active == 2 and (
                c.execute("SELECT count(*) FROM queue WHERE active!=2").fetchone()[0]
                >= 30
                or (
                    prod
                    and c.execute(
                        "SELECT count(*) FROM queue WHERE owner=? AND active!=2",
                        (owner.get(),),
                    ).fetchone()[0]
                    >= 4
                )
            ):
                raise HTTPException(429, "Queue full")
            quota(c, id)
            duplicate(c, Download.model_validate_json(row["payload"]), id)
            j.pop("error", None)
            j.pop("processing", None)
            j.update(stage="Queued", speed=0, prior=0)
            c.execute(
                "UPDATE queue SET state=?,active=0,updated=?,cancel=0 WHERE id=?",
                (json.dumps(j), time.time(), id),
            )
        elif active != 2:
            if action == "pause" and phase(j) not in pausable:
                raise HTTPException(409, "Pause is only available during transfer.")
            if active == 1:
                c.execute(
                    "UPDATE queue SET cancel=? WHERE id=?",
                    (2 if action == "pause" else 1, id),
                )
            else:
                j.update(stage="Paused" if action == "pause" else "Cancelled")
                c.execute(
                    "UPDATE queue SET state=?,active=?,updated=? WHERE id=?",
                    (json.dumps(j), 3 if action == "pause" else 2, time.time(), id),
                )
                if action == "cancel":
                    purge(id)
    if active == 1 and id in tasks:
        await asyncio.wait([tasks[id]], timeout=4)
    return await status(id)


@app.post("/api/download/cancel/{id}")
async def cancel(id: str):
    return await control(id, "cancel")


@app.post("/api/download/manage/{action}/{id}")
async def manage(
    action: Literal["pause", "resume", "cancel", "retry", "remove"], id: str
):
    return await control(id, action)


@app.post("/api/download/bulk/{action}")
async def bulk(action: Literal["pause", "resume"]):
    pending = [
        control(j["id"], action)
        for j in await listing_jobs()
        if (phase(j) in pausable if action == "pause" else j["stage"] == "Paused")
    ]
    await asyncio.gather(*pending, return_exceptions=True)
    return await listing_jobs()


@app.post("/api/download/folder")
async def folder():
    if prod:
        raise HTTPException(403, "Local only")
    path = Path(settings().directory)
    path.mkdir(exist_ok=True, parents=True)
    if os.name == "nt":
        os.startfile(str(path))
    else:
        await asyncio.create_subprocess_exec(
            "open" if sys.platform == "darwin" else "xdg-open", str(path)
        )
    return {"ok": True}


@app.get("/api/download/progress/{id}")
async def events(id: str):
    await status(id)

    async def stream():
        while True:
            j = await status(id)
            finished = j["stage"] in terminal
            yield "data: " + json.dumps(j) + "\n\n"
            if finished:
                break
            await asyncio.sleep(0.35)

    return StreamingResponse(stream(), media_type="text/event-stream")


def cleanup(folder):
    import time

    for p in folder.glob(".ae-????????"):
        if (
            p.is_dir()
            and p.resolve() == p
            and (p / "ae-owned").is_file()
            and time.time() - p.stat().st_mtime > 86400
        ):
            for f in p.iterdir():
                if f.is_file() and f.name.startswith(("source.", "converted.")):
                    f.unlink(missing_ok=True)
            try:
                (p / "ae-owned").unlink()
                p.rmdir()
            except OSError:
                pass


if not prod and settings().cleanup:
    try:
        cleanup(Path(settings().directory))
    except OSError:
        logging.getLogger(__name__).warning('{"event":"cleanup_skipped"}')
if (root / "dist").exists():
    app.mount("/", StaticFiles(directory=root / "dist", html=True))
