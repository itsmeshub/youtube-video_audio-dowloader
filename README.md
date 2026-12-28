# AudioExtract 2.1.0
Made with ❤️ by @shubhh

Save authorized YouTube media locally. Choose Video, Audio or Video Only. No analytics, ads, paid APIs or cloud conversion.

![Desktop running in Edge](screens/1280.png)
[Mobile screenshot](screens/375.png)

## Download Manager
![Paused job after browser refresh](screens/manager.png)

Fetch a link on Home and start a transfer. Open Download Manager to see recent jobs after reloading the browser or restarting the app. The manager reports per-stream transfer bytes and ETA. Processing has separate FFmpeg progress. Unknown measurements show a dash.

Pause keeps data/partials and releases the job slot. Pause All affects queued, reconnecting and downloading jobs. Use Resume or Resume All to continue. A source may restart a stream if it ignores byte ranges. The manager warns when detected. If a source changed, remove the failed job and fetch again. Cancel discards partial data. Removing a finished card leaves its file and history. Open Download Folder opens the current local destination.

In Settings choose Stable (1 fragment, 1 job), Balanced (4 fragments, 2 jobs) or Turbo (16 fragments, 1 job, local default). Alternatively choose 1/4/8/16 fragment workers and 1–5 jobs. Save settings. Priority applies to new jobs waiting for a free slot. Custom KiB/s is per transfer and switches to one fragment worker. Unlimited adds no app speed cap. Additional workers help only on supported fragmented sources. The manager lowers concurrency after transient errors and retries with backoff. Set retries to 0 to disable manager retries. yt-dlp may still perform internal fragment retries.

Interrupted jobs resume by default on the next startup. Turn off automatic resume to start them paused. Jobs paused manually remain paused. Keep the database and partials together. Local failed job data and finished cards are retained for seven days. History persists until removed or expired.

## Windows
1. Extract the entire archive to a writable short path such as C:\Apps\AudioExtract. To upgrade an older installation stop it first and back up data and downloads. Copy the release into the existing directory. Do not delete data/local.db. The first API startup adds columns and retains local preferences and history. A fresh directory starts with its own history.
2. Use Python 3.12 (3.11 minimum), Node 24 with npm, FFmpeg and FFprobe on PATH. In PowerShell install only missing tools using winget install Python.Python.3.12, winget install OpenJS.NodeJS.LTS or winget install Gyan.FFmpeg. Reopen the terminal. Check python -V, node -v, npm.cmd -v, ffmpeg -version and ffprobe -version.
3. Double-click start.bat. First setup needs internet for dependencies. On an existing installation run setup.bat once to refresh dependencies. Keep the console open. Visit http://127.0.0.1:8765 and refresh any old tabs. stop.bat signals only this project's launcher. build.bat refreshes the static client. update-downloader.bat upgrades yt-dlp in .venv.

## Workflow
Paste a standard, shortened, Shorts, Music or completed live URL and choose Fetch Media. Quality entries show actual source metadata. Best available sorts by height, FPS and reported bitrate. Advanced filters source codecs. MP4 accepts H.264, HEVC and AV1 and uses AAC audio. Select H.264 for older players. WebM requires VP9 or AV1 and uses Opus. MKV supports mixed codecs. Original chooses a compatible container and may remux. Video is never upscaled or re-encoded. The server can convert audio for container compatibility. Video Only intentionally removes sound. Sizes marked ~ are estimates. Separate transfers report progress per stream.

Audio supports original bestaudio, MP3 at 128/192/256/320 kbps, WAV 16/24-bit source/44100/48000 Hz, AAC, M4A, Opus and FLAC. Increasing bitrate or saving to WAV/FLAC cannot recover source detail. Original requires a separate audio stream. Metadata is added where supported.

Jobs can be queued, cancelled and retried. The server writes files to Downloads/AudioExtract by default. Browser downloads are extra copies. Search history, sort and filter by mode, resolution or format. Removing history keeps files on disk until any configured expiration. Reopen Download Manager after refreshing to see active jobs. Save settings explicitly.

## Architecture
    React + TypeScript + Tailwind + Motion (Vite build)
        | Axios REST, EventSource SSE, Range playback
    FastAPI / Uvicorn (server.py, launch.py)
        | SQLite history, settings, session jobs and expiry
        | downloader.py -> yt-dlp -> selected media streams
        | media.py -> FFmpeg -> FFprobe -> approved output folder

Local and hosted jobs use a SQLite queue and bounded asyncio tasks. Run one local server per database. Hosted workers can share a database on one host. Use a single storage volume with SQLite locking. Do not distribute this queue across machines. See DEPLOYMENT.md for Linux, Docker, HTTPS and limits. Read SECURITY.md and TEST_REPORT.md before considering deployment.

## API
Local interactive docs at /docs. All routes below start with /api. Use JSON and retain the session cookie on hosted installs.
- POST /media/info, /media/formats or /video/info with {"url":"https://youtu.be/abcdefghijk"} (illustrative ID).
- POST /download/start with the URL plus mode ("Video", "Video Only", "Audio"), stream (format_id or "best"), container ("Original", "MP4", "MKV", "WebM"). Audio uses format, bitrate, depth and rate as in 1.0. Mode defaults to Audio for older clients. Returns 202 and an id.
- GET /download/status/{id}, /download/progress/{id} (SSE), /download/file/{id} (optional ?preview=true), POST /download/cancel/{id}. Retry continues the saved selection after source checks.
- GET /download/jobs lists this session. POST /download/manage/{action}/{id} accepts pause, resume, retry, cancel or remove. POST /download/bulk/{action} accepts pause or resume. POST /download/folder is local only.
- GET /history, DELETE /history/{id} or /history. GET /settings and PUT /settings (local). GET /health and /ready.
- 403 origin or managed settings, 404 missing or unowned, 409 duplicate, 413 oversized, 422 invalid input, 429 quotas, 502 source failure.

## Development and testing
Run setup.bat then test.bat. For Edge tests on Windows install npm install --no-save playwright-core then run .venv\Scripts\python e2e.py. Test port 8766 must be free. For development start the API then npm run dev -- --host 127.0.0.1 --port 5173. CI is defined in .github/workflows/ci.yml.

## Troubleshooting
Keep the path short on Windows. For port conflicts stop the older instance. Use a writable local drive and check free space. For extraction failures update yt-dlp, check Node and public availability. Some videos or formats may be unavailable. Browser codec support varies. Try a compatible local player for MKV, HEVC and AV1. Copy and paste manually if the browser denies clipboard access. Thumbnail requests contact YouTube.

Use only media you own or are allowed to save. Follow platform terms and copyright restrictions. The application provides no authentication or restriction bypass.
