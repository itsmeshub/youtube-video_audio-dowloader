import os
import re
import shutil
import subprocess
from fractions import Fraction
from functools import lru_cache

MAX = int(os.getenv("AE_BYTES", "8589934592"))
DURATION = int(os.getenv("AE_SECONDS", "14400"))
TIME = int(os.getenv("AE_TIMEOUT", "7200"))


class Problem(Exception):
    pass


@lru_cache
def codecs():
    table = subprocess.check_output(
        ["ffmpeg", "-hide_banner", "-codecs"], text=True, errors="replace"
    )
    return set(re.findall(r"^\s*D.....\s+(\w+)", table, re.MULTILINE))


def family(v):
    for prefix, key in [
        ("avc", "h264"),
        ("h264", "h264"),
        ("h265", "hevc"),
        ("hev", "hevc"),
        ("hvc", "hevc"),
        ("vp9", "vp9"),
        ("vp09", "vp9"),
        ("av01", "av1"),
        ("av1", "av1"),
    ]:
        if v.startswith(prefix):
            return key
    return ""


def choices(formats):
    videos = []
    audio = []
    for f in formats:
        if f.get("has_drm") or not re.fullmatch(
            r"[\w.-]+", str(f.get("format_id") or "")
        ):
            continue
        x = {
            k: f.get(k)
            for k in (
                "format_id",
                "protocol",
                "language",
                "ext",
                "height",
                "width",
                "fps",
                "acodec",
                "vcodec",
                "dynamic_range",
                "abr",
                "filesize",
                "filesize_approx",
                "tbr",
            )
        }
        if x["vcodec"] == "none" and x["acodec"] not in (None, "none"):
            audio.append(x)
        elif x["height"] and (key := family(x["vcodec"] or "")) and key in codecs():
            x["family"] = key
            videos.append(x)
    return sorted(
        videos, key=lambda x: (x["height"], x["fps"] or 0, x["tbr"] or 0), reverse=True
    ), audio[::-1]


def select(v, o):
    video = next((x for x in v["videos"] if o.stream in ("best", x["format_id"])), None)
    if not video:
        raise Problem("Video stream unavailable. Fetch media again.")
    key = video["family"]
    ext = o.container.lower()
    if ext == "original":
        ext = (
            "webm"
            if key in ("vp9", "av1") and video["ext"] == "webm"
            else "mp4"
            if key in ("h264", "hevc", "av1")
            else "mkv"
        )
    if ext == "webm" and key not in ("vp9", "av1"):
        raise Problem("WebM needs VP9 or AV1. Choose MKV.")
    if ext == "mp4" and key == "vp9":
        raise Problem("Choose MKV or WebM for VP9.")
    audio = None
    if o.mode == "Video":
        tracks = v["formats"]
        if tracks:
            audio = next(
                (
                    a
                    for a in tracks
                    if (ext == "webm" and a["acodec"] == "opus")
                    or (ext == "mp4" and a["acodec"].startswith(("mp4a", "aac")))
                ),
                tracks[0],
            )
        elif video["acodec"] not in (None, "none"):
            audio = video
        else:
            raise Problem("Audio unavailable. Select Video Only.")
        if o.container == "Original" and (
            (ext == "webm" and audio["acodec"] != "opus")
            or (ext == "mp4" and not audio["acodec"].startswith(("mp4a", "aac")))
        ):
            ext = "mkv"
    return video, audio, ext


def reserve(folder, streams):
    needed = sum(
        x.get("filesize") or x.get("filesize_approx") or 0 for x in streams if x
    )
    if needed > MAX:
        raise Problem("Source exceeds the download limit.")
    if shutil.disk_usage(folder).free < needed * 2 + 128 * 1024**2:
        raise Problem("Insufficient disk space for streams and output.")


def ff_progress(j, line, duration):
    if duration and line.startswith("out_time_us="):
        try:
            j["processing"] = min(
                100, max(0, float(line.split("=")[1]) / 10000 / duration)
            )
        except ValueError:
            pass


async def merge(o, v, j, tmp, fetch, run, url):
    video, audio, ext = select(v, o)
    reserve(tmp, [video, audio if audio != video else None])
    j.update(
        stage="Downloading video",
        resolution=video["height"],
        fps=video["fps"],
        format=ext.upper(),
    )
    src = await fetch(url, tmp, j, video["format_id"], "visual")
    args = ["-i", src]
    if audio and audio != video:
        j.update(
            stage="Downloading audio",
            prior=src.stat().st_size,
            bytes=0,
            percent=None,
            total=None,
            speed=0,
            eta=0,
        )
        snd = await fetch(url, tmp, j, audio["format_id"], "sound")
        args += ["-i", snd]
    args += ["-map", "0:v:0", "-c:v", "copy"]
    if audio:
        ac = audio["acodec"]
        enc = (
            "aac"
            if ext == "mp4" and not ac.startswith(("mp4a", "aac"))
            else "libopus"
            if ext == "webm" and ac != "opus"
            else "copy"
        )
        args += ["-map", "0:a:0" if audio == video else "1:a:0", "-c:a", enc]
        if enc != "copy":
            args += ["-b:a", "192k"]
        j.update(
            stage="Merging streams" if enc == "copy" else "Converting audio and merging"
        )
    else:
        args += ["-an"]
        j.update(stage="Packaging video")
    if ext == "mp4":
        args += ["-movflags", "+faststart"]
    out = tmp / ("converted." + ext)
    await run(
        "ffmpeg",
        "-nostdin",
        "-xerror",
        "-progress",
        "pipe:1",
        *args,
        "-metadata",
        "title=" + v["title"],
        out,
        timeout=TIME,
        on_line=lambda line: ff_progress(j, line, v["duration"]),
    )
    return out


def verify(probe, o, v):
    tracks = probe["streams"]
    a = next((x for x in tracks if x["codec_type"] == "audio"), None)
    b = next((x for x in tracks if x["codec_type"] == "video"), None)
    if bool(a) != (o.mode != "Video Only") or bool(b) != (o.mode != "Audio"):
        raise Problem("Incorrect output tracks.")
    duration = float(probe["format"].get("duration") or 0)
    if not duration or (
        v["duration"] and abs(duration - v["duration"]) > max(2, v["duration"] * 0.002)
    ):
        raise Problem("Incomplete output duration.")
    fps = None
    if b:
        source, _, ext = select(v, o)
        if not set(probe["format"]["format_name"].split(",")) & {
            ext,
            {"mkv": "matroska"}.get(ext),
        }:
            raise Problem("Incorrect output container.")
        if (
            b["height"] != source["height"]
            or (source["width"] and b["width"] != source["width"])
            or b["codec_name"] != source["family"]
        ):
            raise Problem("Video does not match selected quality.")
        fps = float(Fraction(b["avg_frame_rate"]))
        if source["fps"] and abs(fps - source["fps"]) > 0.6:
            raise Problem("Frame rate mismatch.")
        if a:
            for k in ("start_time", "duration"):
                if k in a and k in b and abs(float(a[k]) - float(b[k])) > 0.5:
                    raise Problem("Audio and video timing mismatch.")
    return {
        "mode": o.mode,
        "resolution": b and b["height"],
        "fps": fps,
        "vcodec": b and b["codec_name"],
        "acodec": a and a["codec_name"],
    }
