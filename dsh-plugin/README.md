# DSH plugin: video content extractor

This directory is a **DeepSeek Harness plugin bundle** (Host + Client) for the Video Content Extractor. It adds:

- the model-facing tool `extract_video_content` to every session in the installed DSH profile;
- a visual settings page under **Settings → 视频提取器 / Video extractor**.

## What it does

Any DSH session can pass a single video URL to the tool. The tool runs this repository's local Python extractor and returns the output directory plus the main file paths and counts. It does not generate a summary.

- Full timestamped speech transcript with per-word confidence and low-confidence flags
- Every Bilibili danmaku entry returned by the web API, plus raw protobuf segments (the manifest records any API cap/shortfall honestly)
- Sampled visual keyframes and local OCR screen text
- Metadata, SRT/VTT, `timeline.md`, README and SHA-256 manifest
- By default, the downloaded original audio and video streams in `media/` (no re-encode)

It runs on the same computer as DSH, serializes extraction jobs so two sessions do not fight for CPU, and cancels the Python process when the tool call is cancelled. It never uploads media. The tool call may wait from tens of seconds up to minutes on CPU.

## Requirements on this machine

The plugin's parent directory must be the `bili-ai-subtitles` checkout containing `extract_video.py`, `backend/`, and `outputs/`:

```text
E:\dsh\bili-ai-subtitles\
  extract_video.py
  backend\.venv\Scripts\python.exe
  dsh-plugin\            <- this bundle; it resolves the project as its parent
    index.js             <- Host: shared job manager + tool + local GUI API
    client.js            <- Client: settings page component
    package.json
    cordis.patch.yml
```

If this bundle is placed elsewhere, set `projectDir` (absolute path of the bili-ai-subtitles checkout) in the plugin row's config, or set the `BILI_AI_SUBTITLES_DIR` environment variable. An optional `pythonPath` can point to a different virtualenv interpreter; otherwise the tool uses `backend\.venv\Scripts\python.exe` on Windows or `backend/.venv/bin/python` elsewhere.

The Python environment and OCR dependencies are installed by the root project's `scripts\setup-backend.ps1` and `scripts\setup-extractor.ps1`. The extractor needs network access to the video site for downloads; OCR and ASR run locally.

## Install in this profile

The repository-level plugin can be installed by the DSH Plugin Manager's **Add plugin** action using this directory, or from an agent with plugin management tools:

```text
plugin_manager action=install_bundle target=E:\dsh\bili-ai-subtitles\dsh-plugin
```

After installation, start a new session (or wait for the next model step in an existing session). You can then say, for example:

> 用 extract_video_content 工具提取这个链接的完整内容：https://www.bilibili.com/video/BV.../?p=1

The tool schema exposes: `url` (required), `language` (`zh` default, `auto`, `en`, `ja`, `ko`), `includeVisual`, `includeOcr`, `includeDanmaku`, `keepMedia` (all default true), `videoHeight` (default 720), `maxFrames` (default 60), and an optional `outputDir`.

## Visual page (GUI)

Open DSH **Settings** and choose **视频提取器** (English UI: **Video extractor**), the entry with order 35 after Models/Agent presets. The page provides:

- a URL field and a **开始提取 / Start extraction** button;
- speech language, visual/OCR, danmaku, original-media switches, plus video-height and max-frames controls;
- live queued/running state, stage, percentage, elapsed time and a collapsible stdout run log;
- cancel, plus recent tasks kept in memory for the current DSH run so you can reopen results;
- on completion: title, transcript/keyframe/OCR/danmaku counts and warnings, the absolute output path, **copy path**, **open output folder**, and an in-page preview with tabs for 时间线 timeline, 逐字稿 transcript, 弹幕 danmaku, 屏幕文字 screen text, and the keyframes contact sheet.

The page and the agent tool call the same in-process job manager, so they share one serial queue and the same success/error/cancel status. The page uses the authenticated local HTTP API under `/plugins/video-content-extractor/api` (`GET/POST /jobs`, `GET /jobs/:id`, `POST /jobs/:id/cancel`, `GET /jobs/:id/file?path=…`, `POST /jobs/:id/reveal`); it does not require a separate server, port or browser.

The in-page text preview keeps the original Markdown source and the image preview shows `frames/contact_sheet.jpg`. The full raw artifact files remain on disk. If the page is not visible after an update, reload DSH (or recompose the bundle with plugin management) and open a new session.

## Notes and limitations

- The GUI is a DSH settings section, not a separate window, port or desktop application.
- It wraps this repository's existing Python extractor; it does not bundle a second copy of the model or Python environment.
- Video support follows `extract_video.py`: normal Bilibili video pages and other single videos handled by yt-dlp; no live streams, playlists, paid courses or DRM-protected content.
- Large outputs stay in `outputs/<videoID>/` on disk; the tool result is a bounded summary with paths, not the full transcript or every danmaku. The page previews selected artifacts on demand rather than embedding everything in the chat.
- Bilibili may limit anonymous danmaku for popular videos. The result includes warnings and the manifest records the reported shortfall; the tool never pretends a capped pool is all history.
- License: MIT (same as the parent repository).
