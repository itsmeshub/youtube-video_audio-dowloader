# 2.1.0 · @shubhh

- SQLite-backed transfer manager, pause/resume, bulk controls, persisted retries, source matching and atomic fragment checkpoints.
- Fragment presets, per-transfer speed control, priority, restart recovery and network backoff.
- Added local HTTP and HLS tests, Range recovery, session checks and proxy quotas. Previous API paths and audio/video workflows retained.

# 2.0.0 · @shubhh

- Upgraded the existing React and FastAPI app with Video, Audio and Video Only modes, dynamic format filters and verified FFmpeg stream merging.
- Added history columns, real transfer and processing events, retry, quality details, About, updated branding and favicon.
- Added production-mode session checks, SQLite worker claims, cleanup, size and duration limits, health probes, container recipes, CI and fixture tests.
- Existing audio endpoints and preferences remain available. Back up the original SQLite database before upgrading. Restore that backup to roll back to 1.0.
