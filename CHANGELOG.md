# Changelog

All notable changes to this project are documented here.

## [0.4.0] - 2026-12-21

### Changed

- **The extractor is now text-only (视频转文字).** It downloads an audio track only to a temporary work folder for local `faster-whisper` recognition and deletes it afterwards. Output contains only `transcript.txt` (all recognized cues, plain text for reading or pasting into an AI), `transcript.srt`, `transcript.vtt`, and a small `manifest.json` with counts and hashes. No audio, video, keyframes, images, OCR, danmaku, raw ASR JSON or README are saved.
- The CLI drops `--no-visual`, `--no-ocr`, `--no-danmaku`, `--no-media`, `--keep-media`, `--video-height`, `--max-frames`, `--sample-interval`, `--max-gap` and `--scene-threshold`. Options are now only `--out`, `--language`, `--model`, `--threads`, `--open`; default output volume drops from MBs to a few KB.
- The startup, progress and completion messages describe four stages: read metadata → temporary audio → local transcription → write text. Manifest schema is `video-text-transcript/1`.
- DSH tool `extract_video_content` parameters are now only `url` and `language`. It returns the transcript/SRT/VTT paths plus cue, character, duration and low-confidence counts. `projectDir` and `pythonPath` plugin config remain supported.

### Added

- **Standalone local browser GUI** (`start-text-gui.bat`, `backend/videopack/webgui.py`, `backend/videopack/webui/`): paste a video URL at `http://127.0.0.1:8790/`, watch stage/progress/elapsed/run log, cancel, then read the complete transcript rendered directly in the page. Includes copy-full-text, download TXT, copy path, open output folder, recent in-memory tasks, light/dark CSS and narrow-screen layout. The stdlib-only server binds only `127.0.0.1`, rejects cross-origin POSTs, runs one job at a time, and serves only generated text/JSON artifacts.
- **DSH plugin bundle** in `dsh-plugin/`: registers `extract_video_content` for every session, and a **Video to text** visual page under DSH Settings (`视频转文字`): URL and language form, live stage/percentage/elapsed/log feedback, cancel, recent tasks, stats, copy path, open output folder, and an in-page plain-text preview with **copy full text**. The GUI and tool share one in-process job manager and serial queue.
- Local authenticated HTTP API for the GUI (`/plugins/video-content-extractor/api`), with job snapshots, cancellation, text-artifact preview whitelist and path-traversal protection. The Host requires `webServer` in addition to `tools`.
- Localized display metadata (English/Chinese), an original SVG icon, a plugin README, and an offline Node smoke test. Installed and reloaded in DSH `0.3.0-rc.4` on 2026-12-21.

### Removed

- `backend/videopack/visuals.py`, `backend/videopack/danmaku.py`, `requirements-extract.txt`, `scripts/setup-extractor.ps1`, RapidOCR/OpenCV/Pillow/Shapely/pyclipper dependencies, the old multi-file report writers, and their OCR/danmaku tests.
- Old generated outputs and optional test/developer caches were cleaned from the working machine (media packs, `.browsers`, pip cache, old benchmark temp). They are reproducible/ignored and not in the repository.

### Verified

- Unit tests cover confidence flags, metadata filtering, text-only file inventory, plain text/SRT/VTT content, schema fields, and absence of media/visual/danmaku artifacts.
- Standalone browser GUI was driven with headless Chromium at 1400px, 1100px dark mode and 430px mobile width: initial page → URL submit → queued/running progress/log → completed transcript → copy full text; zero console/page errors and no horizontal overflow. Real P64 test output: 29 short cues / 368 characters (396 with line breaks) / 01:16 duration / 5 low-confidence segments; only text files written.
- DSH `extract_video_content` tool call was repeated after the text-only update and returned the new transcript.txt / SRT / VTT paths plus counts.

## [0.3.0] - 2026-12-21

### Added

- **Full danmaku archival for Bilibili normal videos**: fetch every 6-minute protobuf segment offered by the public web API, keep each raw `.bin` response byte-for-byte, parse all `DanmakuElem` fields (time, mode, color, fontsize, sender hash, content, weight, attr, etc.), deduplicate only by identical `dmid`, and write `danmaku.jsonl` plus the time-ordered readable `danmaku.md`.
- Transparent danmaku coverage: record per-part API declared count, actual saved unique count, shortfall, all-parts video stat, fetched/failed segments and warnings instead of pretending an anonymous capped pool is the complete history.
- **Preserve original media streams by default**: downloaded audio and the sampled video stream remain in `media/` without re-encoding; use `--no-media` to skip them. `--keep-media` stays as a compatibility flag.
- `--no-danmaku` opt-out, optional `BILI_SESSDATA` env hint for better logged-in coverage (input only; never written to the pack).
- `danmaku.md`, `danmaku.jsonl`, `raw/danmaku/view.bin`, `raw/danmaku/seg_*.bin`, `raw/bilibili_view.json`.
- Offline tests for protobuf wire decoding, view config decoding, and danmaku artifact rendering.

### Verified

- Real Bilibili P64 extraction on 2026-12-21: 4 unique danmaku (API declared 4 for that part; all-parts stat 2017), one raw segment 585 bytes, all 4 entries preserved; 25 files including retained audio (1.27MB) and 720p video stream (1.56MB), total about 4.09MB.
- Popular video probe showed the API cap explicitly: all-parts stat 153,384, current-part API declared 2,000, anonymous segment returned 1,405; manifest records the shortfall. No filtering/sampling is applied by this tool.

## [0.2.0] - 2026-12-21

### Added

- **Video Content Extractor** (`extract_video.py` / `extract-video.bat`): turn a video URL into a low-loss, traceable content pack instead of a summary.
- Full local transcript with sentence timestamps, raw faster-whisper segments, word timings/probabilities, avg_logprob, SRT/VTT output.
- Independent low-confidence flags: a cue is marked ⚠ when its raw segment has low avg log-probability or contains a word with probability below 0.2.
- Local visual extraction with PyAV: change-aware keyframes (1s sampling, scene threshold + periodic anchors, frame cap), contact sheet, and per-frame scores.
- Local RapidOCR screen-text extraction with raw boxes/scores, reading-order line grouping, similar-screen deduplication, and `screen-text.md` + `timeline.md`.
- Normalized metadata, coverage statistics, file SHA-256 manifest, README guide, optional `--keep-media` original audio/video, and `--no-visual` / `--no-ocr` lightweight modes.
- `scripts/setup-extractor.ps1`, `requirements-extract.txt`, `VIDEO_EXTRACTOR.md`, and offline unit tests for extractor helpers.

### Verified

- Real Bilibili 01:16 part extracted end to end on CPU: 21 raw speech segments → 29 short cues, 99.5% speech coverage, 5 low-confidence segments flagged, 8 keyframes, 3 OCR screen segments, 1.35 MB pack; all relative links valid.

### Notes

- Generated `outputs/` packs are local-only and ignored by Git; they can contain copyrighted video frames and transcripts.
- The extractor samples pictures and OCR does not preserve motion, tone, music, or every frame; it is a content index, not a substitute for watching the original.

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
