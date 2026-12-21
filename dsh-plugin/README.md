# DSH plugin: video to text

This directory is a **DeepSeek Harness plugin bundle** (Host + Client) for the local Video-to-Text tool. It adds:

- the model-facing tool `extract_video_content` to every session in the installed DSH profile;
- a visual settings page under **Settings → 视频转文字 / Video to text**.

The repository also ships a standalone browser GUI (input a URL, read/copy the transcript in the page) via `start-text-gui.bat` at `http://127.0.0.1:8790/`. Use that if you do not want to open DSH Settings.

## What it does

Give it one video URL. It downloads only the audio for local `faster-whisper` speech recognition, then deletes that temporary audio. The output directory receives **text only**:

```text
transcript.txt     所有识别出的文字，纯文本；直接阅读或复制给 AI
transcript.srt     带时间轴的字幕文件
transcript.vtt     网页字幕文件
manifest.json      很小的技术清单：标题、计数、文件大小与 SHA-256
```

It does **not** save audio, video, keyframes, images, OCR, Bilibili danmaku or raw ASR JSON. It does not generate a summary. The plain text is complete (all recognized cues); low-confidence segments are counted in the manifest and shown as a warning in the GUI.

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

`scripts\setup-backend.ps1` creates the venv, installs `backend\requirements.txt` and downloads the Whisper model. No extra OCR setup is needed now.

## Install in this profile

The repository-level plugin can be installed by the DSH Plugin Manager's **Add plugin** action using this directory, or from an agent with plugin management tools:

```text
plugin_manager action=install_bundle target=E:\dsh\bili-ai-subtitles\dsh-plugin
```

After installation, start a new session (or wait for the next model step in an existing session). You can then say:

> 用 extract_video_content 把这条视频转成文字：https://www.bilibili.com/video/BV.../?p=1

The tool schema exposes only `url` (required) and `language` (`zh` default, `auto`, `en`, `ja`, `ko`). The result returns the output directory, paths to `transcript.txt`, `transcript.srt` and `transcript.vtt`, plus counts of cues / characters / low-confidence segments.

## Visual page (GUI)

Open DSH **Settings** and choose **视频转文字** (English UI: **Video to text**). The page provides:

- a URL field, speech-language selector and **开始转文字 / Transcribe** button;
- live queued/running state, stage, percentage, elapsed time and a collapsible stdout run log;
- cancel, plus recent tasks kept in memory for the current DSH run so you can reopen results;
- on completion: cue/character/duration counts, a low-confidence warning when relevant, the output path, **copy path**, **open output folder**;
- an in-page plain-text preview of `transcript.txt` with a **复制全文 / Copy full text** button, ideal for pasting into an AI chat.

The page and the agent tool call the same in-process job manager, so they share one serial queue and the same success/error/cancel status. The page uses the authenticated local HTTP API under `/plugins/video-content-extractor/api` (`GET/POST /jobs`, `GET /jobs/:id`, `POST /jobs/:id/cancel`, `GET /jobs/:id/file?path=…`, `POST /jobs/:id/reveal`); it needs no separate port or browser. Only text artifacts (`.txt`, `.srt`, `.vtt`, `.json`) can be previewed.

If the page is not visible after an update, reload DSH (or recompose the bundle with plugin management) and open a new session.

## Notes and limitations

- The GUI is a DSH settings section, not a separate window, port or desktop application.
- It wraps this repository's existing Python extractor; it does not bundle a second copy of the model or Python environment.
- Video support follows `extract_video.py`: normal Bilibili video pages and other single videos handled by yt-dlp; no live streams, playlists, paid courses or DRM-protected content.
- Outputs stay in `outputs/<videoID>/` on disk. They are only a few text files, a few KB per ordinary video.
- ASR can make mistakes, especially on names and technical terms. The manifest records how many low-confidence segments there were; use the timestamped SRT/VTT or the original video to check them.
- License: MIT (same as the parent repository).
