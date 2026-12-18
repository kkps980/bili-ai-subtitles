# Changelog

All notable changes to this project are documented here.

## [0.1.0] - 2026-12-18

### Added

- Initial public release.
- Manifest V3 browser extension for normal Bilibili video pages and multi-part videos.
- SPA-aware identity tracking (`BV id + ?p=`): switching parts or videos automatically cancels the old job and starts the new one without a page refresh.
- In-player AI subtitle pill with progress, live cue counts, stop/retry/regenerate controls, and settings entry.
- Popup and options page: auto-start, language selection, subtitle size, backend health, current-video status.
- Local FastAPI backend on `127.0.0.1:8765`: validates Bilibili URLs, fetches the current part's audio with yt-dlp, transcribes locally with faster-whisper on CPU, returns progressive cue snapshots and caches completed tracks.
- Short-cue builder with word timestamps, fallback splitting, SRT/VTT export.
- Windows setup scripts that install the Python environment and download + SHA-256 verify the pinned `Systran/faster-whisper-small` model from hf-mirror.
- Origin guard on the local API: ordinary website origins are rejected; extension origins and the local docs origin are allowed. Wildcard CORS removed.
- Unit tests for URL identity, captioning, and the live Origin guard; optional Playwright end-to-end test against real Bilibili pages.
- MIT license and third-party notices.

### Known limitations

- Normal `/video/` pages only; live streams, bangumi, paid courses and DRM-protected media are not supported.
- Whisper Small favors speed over exact spelling of domain-specific terms.
- Streaming is sequential from the start of the video; cached playback supports arbitrary seeking.
- Native fullscreen on the `<video>` element itself may hide DOM overlays; use the in-player or web fullscreen instead.
