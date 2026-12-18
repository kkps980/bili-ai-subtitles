"""Bilibili URL validation and audio extraction through yt-dlp."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

import yt_dlp

ALLOWED_HOSTS = {"www.bilibili.com", "bilibili.com", "m.bilibili.com"}
VIDEO_RE = re.compile(r"/video/(BV[0-9A-Za-z]{10}|av\d+)", re.IGNORECASE)


class BilibiliUrlError(ValueError):
    """The supplied URL is not a supported normal Bilibili video URL."""


class DownloadCancelled(Exception):
    """Raised from a yt-dlp progress hook when the user cancels a job."""


@dataclass(frozen=True)
class VideoRef:
    video_id: str
    page: int
    canonical_url: str
    key: str


def canonicalize_url(url: str) -> VideoRef:
    """Return the stable identity of a normal Bilibili video part.

    Bilibili adds many tracking query parameters and uses SPA navigation for
    episode changes. Only the video id and p (part) matter for subtitle
    identity, so cache keys and API requests use this canonical form.
    """
    if not isinstance(url, str) or not url.strip():
        raise BilibiliUrlError("缺少B站视频链接")
    try:
        parsed = urlparse(url.strip())
    except ValueError as exc:
        raise BilibiliUrlError("视频链接格式不正确") from exc
    if parsed.scheme not in ("http", "https"):
        raise BilibiliUrlError("只支持 http/https 的B站视频链接")
    hostname = (parsed.hostname or "").lower().rstrip(".")
    if hostname not in ALLOWED_HOSTS:
        raise BilibiliUrlError("只支持 www.bilibili.com 的普通视频链接")
    match = VIDEO_RE.search(parsed.path)
    if not match:
        raise BilibiliUrlError("链接里找不到 BV 号或 av 号")
    raw_id = match.group(1)
    video_id = "av" + raw_id[2:] if raw_id.lower().startswith("av") else raw_id
    values = parse_qs(parsed.query).get("p", ["1"])
    try:
        page = int(values[0])
    except (TypeError, ValueError):
        page = 1
    if page < 1:
        page = 1
    canonical_url = f"https://www.bilibili.com/video/{video_id}/?p={page}"
    return VideoRef(video_id=video_id, page=page, canonical_url=canonical_url, key=f"{video_id}:p{page}")


def download_audio(
    ref: VideoRef,
    work_dir: Path,
    *,
    on_progress: Callable[[float], None] | None = None,
    on_info: Callable[[dict[str, Any]], None] | None = None,
    cancel_event: Any | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Download only this part's best available audio track (no ffmpeg needed)."""
    work_dir.mkdir(parents=True, exist_ok=True)
    last_progress = -1.0

    def check_cancelled() -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise DownloadCancelled("任务已取消")

    def hook(status: dict[str, Any]) -> None:
        nonlocal last_progress
        check_cancelled()
        if status.get("status") != "downloading" or on_progress is None:
            return
        total = status.get("total_bytes") or status.get("total_bytes_estimate")
        downloaded = status.get("downloaded_bytes") or 0
        if not total:
            return
        fraction = max(0.0, min(1.0, float(downloaded) / float(total)))
        if fraction >= last_progress + 0.015 or fraction >= 1.0:
            last_progress = fraction
            on_progress(fraction)

    options: dict[str, Any] = {
        # Audio-only DASH streams usually need no ffmpeg merge. Fall back to
        # yt-dlp's normal best format if a video offers no standalone audio.
        "format": "bestaudio[ext=m4a]/bestaudio/best",
        "outtmpl": str(work_dir / "audio.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "consoletitle": False,
        "color": "never",
        "retries": 4,
        "fragment_retries": 4,
        "socket_timeout": 30,
        "cachedir": False,
        "progress_hooks": [hook],
    }
    check_cancelled()
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(ref.canonical_url, download=True)
            check_cancelled()
            if not isinstance(info, dict):
                raise RuntimeError("yt-dlp 没有返回视频信息")
            duration = info.get("duration") or 0
            try:
                duration = float(duration)
            except (TypeError, ValueError):
                duration = 0.0
            summary = {
                "title": str(info.get("title") or ref.video_id),
                "duration": duration,
                "id": str(info.get("id") or ""),
                "uploader": str(info.get("uploader") or info.get("channel") or ""),
                "webpage_url": str(info.get("webpage_url") or ref.canonical_url),
            }
            if on_info is not None:
                on_info(summary)
    except DownloadCancelled:
        raise
    except Exception as exc:  # surface a short, user-facing error to the job manager
        raise RuntimeError(f"获取B站音轨失败: {exc}") from exc

    file_path: Path | None = None
    requested = info.get("requested_downloads") or []
    if requested and isinstance(requested[0], dict) and requested[0].get("filepath"):
        candidate = Path(requested[0]["filepath"])
        if candidate.exists():
            file_path = candidate
    if file_path is None:
        candidates = sorted(work_dir.glob("audio.*"))
        if candidates:
            file_path = candidates[0]
    if file_path is None or not file_path.exists():
        raise RuntimeError("音轨下载完成，但找不到音频文件")
    return file_path, summary
