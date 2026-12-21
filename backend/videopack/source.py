"""Source metadata and temporary audio download via yt-dlp."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import yt_dlp

from videopack import douyin

ProgressCallback = Callable[[float], None]


def _cookie_header() -> str | None:
    """Read the optional per-job Cookie header from the environment."""
    raw = (os.environ.get("BILI_AI_COOKIE") or "").strip()
    if raw.lower().startswith("cookie:"):
        raw = raw[7:].strip()
    raw = " ".join(line.strip() for line in raw.splitlines() if line.strip())
    return raw or None


class VideoPackError(RuntimeError):
    """A user-facing extraction error."""


def validate_url(url: str) -> str:
    url = (url or "").strip().strip('"').strip("'")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise VideoPackError("请输入一个完整的 http/https 视频链接")
    return url


def probe_video(url: str) -> dict[str, Any]:
    """Fetch metadata without downloading media."""
    url = validate_url(url)
    if douyin.is_douyin_url(url):
        try:
            return douyin.probe(url, cookie=_cookie_header())
        except Exception as exc:
            raise VideoPackError(f"无法读取这个抖音视频：{exc}") from exc
    options = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "skip_download": True,
        "socket_timeout": 30,
        "retries": 2,
    }
    cookie = _cookie_header()
    if cookie:
        options["http_headers"] = {"Cookie": cookie}
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:
        raise VideoPackError(f"无法读取这个视频链接：{exc}") from exc
    if not isinstance(info, dict):
        raise VideoPackError("这个链接没有返回视频信息")
    if info.get("_type") in ("playlist", "multi_video"):
        raise VideoPackError("当前只处理单个视频链接；这是播放列表或多个条目")
    if info.get("entries") and not info.get("formats"):
        raise VideoPackError("当前只处理单个视频链接；这是播放列表或多个条目")
    return info


def _duration(info: dict[str, Any]) -> float:
    try:
        return float(info.get("duration") or 0)
    except (TypeError, ValueError):
        return 0.0


def normalize_metadata(info: dict[str, Any], original_url: str) -> dict[str, Any]:
    """Keep useful, bounded metadata without expired signed media URLs."""

    def scalar(value: Any) -> Any:
        return value if isinstance(value, (str, int, float, bool, type(None))) else None

    def chapter_list(value: Any) -> list[dict[str, Any]]:
        chapters: list[dict[str, Any]] = []
        if not isinstance(value, list):
            return chapters
        for item in value:
            if not isinstance(item, dict):
                continue
            start = item.get("start_time", item.get("start"))
            end = item.get("end_time", item.get("end"))
            try:
                start_f = float(start) if start is not None else None
                end_f = float(end) if end is not None else None
            except (TypeError, ValueError):
                start_f = end_f = None
            title = item.get("title")
            if title or start_f is not None:
                chapters.append({"start": start_f, "end": end_f, "title": str(title or "")})
        return chapters

    subtitles = info.get("subtitles") if isinstance(info.get("subtitles"), dict) else {}
    automatic = info.get("automatic_captions") if isinstance(info.get("automatic_captions"), dict) else {}
    return {
        "originalUrl": original_url,
        "webpageUrl": scalar(info.get("webpage_url")),
        "extractor": scalar(info.get("extractor")) or scalar(info.get("extractor_key")),
        "id": scalar(info.get("id")),
        "title": scalar(info.get("title")) or scalar(info.get("fulltitle")) or "未命名视频",
        "fullTitle": scalar(info.get("fulltitle")),
        "description": scalar(info.get("description")) or "",
        "uploader": scalar(info.get("uploader")) or scalar(info.get("channel")) or "",
        "uploaderId": scalar(info.get("uploader_id")) or scalar(info.get("channel_id")) or "",
        "duration": _duration(info),
        "uploadDate": scalar(info.get("upload_date")),
        "timestamp": scalar(info.get("timestamp")),
        "viewCount": scalar(info.get("view_count")),
        "likeCount": scalar(info.get("like_count")),
        "commentCount": scalar(info.get("comment_count")),
        "tags": [str(tag) for tag in (info.get("tags") or []) if tag is not None][:100],
        "categories": [str(c) for c in (info.get("categories") or []) if c is not None][:50],
        "chapters": chapter_list(info.get("chapters")),
        "availableSubtitleLanguages": sorted(str(k) for k in subtitles.keys())[:80],
        "availableAutoCaptionLanguages": sorted(str(k) for k in automatic.keys())[:80],
        "playlist": scalar(info.get("playlist")),
        "playlistIndex": scalar(info.get("playlist_index")),
        "extractorMetadata": {
            "bvid": scalar(info.get("bvid")),
            "cid": scalar(info.get("cid")),
            "part": scalar(info.get("part")),
            "aid": scalar(info.get("aid")),
        },
    }


def _find_downloaded(work_dir: Path, stem: str) -> Path:
    candidates = [
        p
        for p in work_dir.glob(stem + ".*")
        if p.is_file() and p.suffix.lower() not in (".part", ".ytdl", ".temp")
    ]
    if not candidates:
        raise VideoPackError(f"下载完成后找不到 {stem} 媒体文件")
    # yt-dlp may leave an older file if a previous run shared the folder. This
    # tool uses a fresh folder per extraction, so there should be exactly one.
    candidates.sort(key=lambda p: p.stat().st_size, reverse=True)
    return candidates[0]


def _download(url: str, work_dir: Path, fmt: str, stem: str, on_progress: ProgressCallback | None) -> tuple[Path, dict[str, Any]]:
    last_reported = -1.0

    def hook(status: dict[str, Any]) -> None:
        nonlocal last_reported
        if on_progress is None or status.get("status") != "downloading":
            return
        total = status.get("total_bytes") or status.get("total_bytes_estimate")
        if not total:
            return
        fraction = max(0.0, min(1.0, float(status.get("downloaded_bytes") or 0) / float(total)))
        if fraction >= last_reported + 0.02 or fraction >= 1.0:
            last_reported = fraction
            on_progress(fraction)

    options = {
        "format": fmt,
        "outtmpl": str(work_dir / f"{stem}.%(ext)s"),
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
    cookie = _cookie_header()
    if cookie:
        options["http_headers"] = {"Cookie": cookie}
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=True)
            if not isinstance(info, dict):
                raise VideoPackError("yt-dlp 没有返回下载信息")
            requested = info.get("requested_downloads") or []
            candidate = None
            if requested and isinstance(requested[0], dict) and requested[0].get("filepath"):
                p = Path(requested[0]["filepath"])
                if p.exists():
                    candidate = p
            if candidate is None:
                candidate = _find_downloaded(work_dir, stem)
    except VideoPackError:
        raise
    except Exception as exc:
        raise VideoPackError(f"下载媒体失败：{exc}") from exc
    if on_progress is not None:
        on_progress(1.0)
    return candidate, info


def download_audio(
    url: str,
    work_dir: Path,
    on_progress: ProgressCallback | None = None,
    *,
    info: dict[str, Any] | None = None,
) -> Path:
    """Download the best audio-only stream, or a combined fallback if required."""
    if douyin.is_douyin_url(url):
        detail = (info or {}).get("_douyin_detail")
        if not isinstance(detail, dict):
            try:
                detail = douyin.probe(url, cookie=_cookie_header())["_douyin_detail"]
            except Exception as exc:
                raise VideoPackError(f"无法读取这个抖音视频：{exc}") from exc
        try:
            return douyin.download_audio(detail, work_dir, on_progress=on_progress, cookie=_cookie_header())
        except Exception as exc:
            raise VideoPackError(f"下载抖音音轨失败：{exc}") from exc
    try:
        path, _ = _download(
            url, work_dir, "bestaudio[ext=m4a]/bestaudio[ext=mp4]/bestaudio/best", "audio", on_progress
        )
    except VideoPackError as exc:
        raise VideoPackError(str(exc) + "（部分网站需要系统安装 ffmpeg）") from exc
    return path
