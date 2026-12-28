# AudioExtract 2.1.0 verification · @shubhh

**Windows local release tested. Public deployment remains unverified.** The upgraded local service returned ready=true and version 2.1.0. No public deployment took place.

## Measurements
Final test_manager.py run used a local, deliberately delayed HTTP server on loopback. The same 578,476-byte synthetic HLS source was fetched via yt-dlp with the fragment checkpoint extension. Wall time includes process startup and extraction. One run per configuration, no claim about internet throughput.

| Fragment workers | Elapsed | Average |
| --- | --- | --- |
| 1 | 2.875 s | 196.5 KiB/s |
| 4 | 2.547 s | 221.8 KiB/s |

The outputs were byte-identical. After interruption a four-worker continuation also matched exactly and did not request segment zero again. A 1,216,470-byte WebM transfer paused at 261,120 bytes. Resume requested that offset. The remaining transfer and processing took 4.84 seconds at a configured ceiling of 512 KiB/s. The timing check tests a lower bound on total time, not instantaneous rate accuracy.

## Final results
- PASS — test_manager.py. Real yt-dlp partial file stayed unchanged while paused. Reopened FastAPI lifecycle and SQLite, resumed at saved byte, verified SHA-256 of the reassembled response. Exercised active restart, 403 and metadata refresh with a new fixture URL, adaptive backoff, a mid-body disconnect, ignored Range fallback with warning and exact final bytes, changed identity rejection, fragment continuation, 206 headers and a suffix request beyond 2 GiB on a sparse file.
- PASS — test_app.py. All seven audio options, yt-dlp local extraction, conversion, duplicate names, history, progress, cancellation, unavailable server, missing FFmpeg and invalid input.
- PASS — test_video.py. FFmpeg MP4, WebM, MKV, silent video, stream matching, timing, corruption rejection, fixture high-resolution selection, concurrency, cancellation, migration, expiration, session isolation including manager actions, disk/rate/input checks and stale record handling.
- PASS — Edge e2e.py and smoke.cjs. Checked 320, 375 and 1280 pixel layouts, manager navigation, pause, refresh, resume, bulk actions, cancel, remove, retry, MP4 retrieval, history and theme. Saved actual screenshots. Browser media uses the synthetic test backend.
- PASS — Node display tests, Ruff, Prettier, TypeScript and Vite production build. Nonblocking warnings from Starlette TestClient and bundled module directives.
- No outstanding failures in these local suites. Development runs exposed fixture naming, frontend JSX and source encoding errors. Corrected and reran.

## Scope and limitations
- NOT RUN — real YouTube transfers or CDN throttling, physical internet outages, 8/16 worker benchmarks, actual 4K/8K transfers, full multi-GB downloads, Windows Explorer interaction, abrupt OS power loss or multi-worker fault injection. The restart test reopens app lifespans against the same database and clears in-memory jobs. It does not simulate a cold machine boot.
- NOT RUN — Docker builds, live Nginx, Linux deployment, remote browser download recovery, hosted quota load tests, remote CI and independent security review. Use private staging and enforce disk and egress restrictions before sharing.
- Source tests use authorized generated media and loopback adapters. No external media fetched. The downloader refreshes metadata and checks stream identifiers, codec, duration, dimensions, protocol and known size. This cannot detect every upstream change with identical metadata. Fragment checkpointing depends on yt-dlp internals. Repeat the integration tests after downloader updates.
- A source may refuse continuation. In that case the affected stream may restart. Browser recovery depends on the browser, cookies and retention. Pause applies to queued, downloading or reconnecting transfers. Interrupted conversions start their processing stage again. Partial data is local to this installation.

## Reproduce
Run setup.bat, test.bat, build.bat, then npm.cmd install --no-save playwright-core and .venv\Scripts\python e2e.py. Launch with start.bat and stop with stop.bat. For private staging see DEPLOYMENT.md.
