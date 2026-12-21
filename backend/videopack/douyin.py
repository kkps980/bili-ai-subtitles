"""Douyin link support through a local installed browser.

Douyin's web API requires signed request parameters and fresh browser cookies,
which yt-dlp's built-in Douyin extractor does not generate. To keep extraction
working without additional cloud services, this module briefly opens the video
page in the locally installed Edge/Chrome (headless, temporary profile), reads
the page's own ``aweme/detail`` JSON response, and downloads only the audio
track to a temporary work folder. Nothing from the browser profile, cookies or
the page is written to the output directory.
"""
from __future__ import annotations

import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/160.0.0.0 Safari/537.36 Edg/160.0.0.0"
)


class DouyinError(RuntimeError):
    pass


def is_douyin_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host == "douyin.com" or host.endswith(".douyin.com")


def _id_from_url(url: str) -> str | None:
    parsed = urlparse(url)
    match = re.search(r"/(?:video|note)/(\d{8,})", parsed.path)
    if match:
        return match.group(1)
    query = parse_qs(parsed.query)
    modal = (query.get("modal_id") or [None])[0]
    if modal and str(modal).isdigit():
        return str(modal)
    return None


def resolve_video_id(url: str) -> tuple[str, str]:
    """Resolve short/share/modal links to (video id, canonical video URL)."""
    video_id = _id_from_url(url)
    if not video_id:
        host = (urlparse(url).hostname or "").lower()
        if host == "v.douyin.com" or host.endswith(".v.douyin.com"):
            try:
                request = Request(url, headers={"User-Agent": _USER_AGENT})
                with urlopen(request, timeout=30) as response:
                    final_url = response.geturl()
                video_id = _id_from_url(final_url)
            except Exception as exc:
                raise DouyinError(f"无法解析这个抖音短链接：{exc}") from exc
    if not video_id:
        raise DouyinError(
            "这个抖音链接没有指向单个视频（例如只是推荐页）。"
            "请复制单个视频的分享链接，或带 modal_id=视频ID 的链接。"
        )
    return video_id, f"https://www.douyin.com/video/{video_id}"


def _launch_browser(playwright: Any) -> Any:
    """Launch an installed Edge/Chrome; fall back to Playwright's Chromium."""
    candidates: list[str] = []
    override = os.environ.get("BILI_AI_BROWSER")
    if override:
        candidates.append(override)
    for name in ("msedge", "chrome", "google-chrome", "chromium"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    if os.name == "nt":
        for base in (os.environ.get("PROGRAMFILES(X86)"), os.environ.get("PROGRAMFILES"), os.environ.get("LOCALAPPDATA")):
            if not base:
                continue
            candidates.extend([
                str(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"),
                str(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"),
            ])
    seen: set[str] = set()
    args = ["--disable-blink-features=AutomationControlled", "--lang=zh-CN"]
    for candidate in candidates:
        if not candidate or candidate in seen or not Path(candidate).is_file():
            continue
        seen.add(candidate)
        try:
            return playwright.chromium.launch(executable_path=candidate, headless=True, args=args)
        except Exception:
            continue
    # Channel lookup is useful on machines where the browser is on PATH under a
    # different directory (and for Playwright-bundled Chromium, if installed).
    for channel in ("msedge", "chrome"):
        try:
            return playwright.chromium.launch(channel=channel, headless=True, args=args)
        except Exception:
            continue
    try:
        return playwright.chromium.launch(headless=True, args=args)
    except Exception as exc:
        raise DouyinError(
            "无法启动本地 Edge/Chrome 来读取抖音视频信息。请确认系统安装了 Edge 或 Chrome；"
            "也可用环境变量 BILI_AI_BROWSER 指定浏览器可执行文件路径。"
        ) from exc


def _browser_cookies(cookie: str | None) -> list[dict[str, Any]]:
    if not cookie:
        return []
    cookies: list[dict[str, Any]] = []
    for part in cookie.split(";"):
        name, separator, value = part.strip().partition("=")
        if not separator or not name.strip():
            continue
        cookies.append({"name": name.strip(), "value": value.strip(), "domain": ".douyin.com", "path": "/"})
    return cookies


def _capture_detail(video_id: str, cookie: str | None = None) -> dict[str, Any]:
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        raise DouyinError(
            "抖音链接需要本机浏览器自动化组件（playwright）。请重新运行 scripts\\setup-backend.ps1。"
        ) from exc

    canonical = f"https://www.douyin.com/video/{video_id}"
    last_title = ""
    with sync_playwright() as playwright:
        browser = _launch_browser(playwright)
        try:
            for attempt in range(3):
                context = browser.new_context(
                    locale="zh-CN",
                    user_agent=_USER_AGENT,
                    viewport={"width": 1280, "height": 900},
                )
                if cookie:
                    context.add_cookies(_browser_cookies(cookie))
                page = context.new_page()
                details: list[dict[str, Any]] = []

                def on_response(response: Any) -> None:
                    if "/aweme/v1/web/aweme/detail/" not in response.url or response.status != 200:
                        return
                    if details:
                        return
                    try:
                        body = response.json()
                        detail = body.get("aweme_detail")
                        if isinstance(detail, dict) and detail:
                            details.append(detail)
                    except Exception:
                        pass

                page.on("response", on_response)
                try:
                    page.goto(canonical, wait_until="domcontentloaded", timeout=45000)
                except Exception:
                    pass
                deadline = time.monotonic() + 25
                while time.monotonic() < deadline and not details:
                    page.wait_for_timeout(500)
                try:
                    last_title = page.title()
                except Exception:
                    pass
                if details:
                    context.close()
                    return details[0]
                context.close()
                if attempt < 2:
                    time.sleep(2)
        finally:
            browser.close()
    detail = f"（页面标题：{last_title[:80]}）" if last_title else ""
    raise DouyinError(
        "抖音页面没有返回视频详情" + detail + "。可能是触发了验证或需要登录；请稍后重试。"
        "如果浏览器刚被过多访问，也可稍等片刻再试。"
    )


def probe(url: str, *, cookie: str | None = None) -> dict[str, Any]:
    """Return yt-dlp-like metadata for a Douyin video, including private detail JSON."""
    video_id, canonical = resolve_video_id(url)
    detail = _capture_detail(video_id, cookie=cookie)
    author = detail.get("author") or {}
    statistics = detail.get("statistics") or {}
    desc = str(detail.get("desc") or "").strip()
    tags = []
    for item in detail.get("text_extra") or []:
        if isinstance(item, dict) and item.get("hashtag_name"):
            tags.append(str(item["hashtag_name"]))
    info: dict[str, Any] = {
        "id": video_id,
        "title": desc or "抖音视频",
        "fulltitle": desc,
        "description": desc,
        "uploader": author.get("nickname") or "",
        "uploader_id": str(author.get("uid") or author.get("sec_uid") or ""),
        "duration": float(detail.get("duration") or 0) / 1000.0,
        "timestamp": detail.get("create_time"),
        "view_count": statistics.get("play_count"),
        "like_count": statistics.get("digg_count"),
        "comment_count": statistics.get("comment_count"),
        "tags": tags[:100],
        "categories": [],
        "chapters": [],
        "webpage_url": canonical,
        "extractor": "Douyin",
        "extractor_key": "Douyin",
        "availableSubtitleLanguages": [],
        "availableAutoCaptionLanguages": [],
        "_douyin_detail": detail,
    }
    return info


def _audio_candidates(detail: dict[str, Any]) -> list[dict[str, Any]]:
    video = detail.get("video") or {}
    candidates: list[dict[str, Any]] = []
    for entry in video.get("bit_rate_audio") or []:
        meta = entry.get("audio_meta") or {}
        urls_field = meta.get("url_list") or {}
        ordered: list[str] = []
        if isinstance(urls_field, dict):
            for key in ("main_url", "backup_url", "fallback_url"):
                value = urls_field.get(key)
                if isinstance(value, str) and value:
                    ordered.append(value)
            for value in urls_field.values():
                if isinstance(value, str) and value and value not in ordered:
                    ordered.append(value)
        elif isinstance(urls_field, list):
            ordered = [value for value in urls_field if isinstance(value, str) and value]
        if ordered:
            candidates.append({
                "urls": ordered,
                "size": int(meta.get("size") or 0),
                "bitrate": int(meta.get("bitrate") or 0),
                "suffix": ".m4a",
                "kind": "audio",
            })
    if candidates:
        candidates.sort(key=lambda item: (item["size"] or item["bitrate"] or 10**18, item["bitrate"]))
        return candidates

    # Fallback: the lowest-bitrate muxed video stream still has usable audio.
    for entry in sorted(video.get("bit_rate") or [], key=lambda item: int(item.get("bit_rate") or 0)):
        play = entry.get("play_addr") or {}
        urls = [value for value in (play.get("url_list") or []) if isinstance(value, str) and value]
        if urls:
            candidates.append({
                "urls": urls,
                "size": int(play.get("data_size") or 0),
                "bitrate": int(entry.get("bit_rate") or 0),
                "suffix": ".mp4",
                "kind": "video",
            })
    if candidates:
        return candidates[:1]
    raise DouyinError("抖音没有返回可下载的音轨。")


def download_audio(
    detail: dict[str, Any],
    work_dir: Path,
    on_progress: Callable[[float], None] | None = None,
    *,
    cookie: str | None = None,
) -> Path:
    """Download only the temporary audio stream into ``work_dir``."""
    candidates = _audio_candidates(detail)
    errors: list[str] = []
    for candidate in candidates:
        for url in candidate["urls"]:
            target = work_dir / ("douyin_audio" + candidate["suffix"])
            headers = {
                "User-Agent": _USER_AGENT,
                "Referer": "https://www.douyin.com/",
                "Accept": "*/*",
            }
            if cookie:
                headers["Cookie"] = cookie
            try:
                request = Request(url, headers=headers)
                last_reported = -1.0
                with urlopen(request, timeout=60) as response:
                    total = int(response.headers.get("Content-Length") or candidate["size"] or 0)
                    received = 0
                    with target.open("wb") as handle:
                        while True:
                            chunk = response.read(256 * 1024)
                            if not chunk:
                                break
                            handle.write(chunk)
                            received += len(chunk)
                            if on_progress is not None and total > 0:
                                fraction = min(1.0, received / total)
                                if fraction >= last_reported + 0.02 or fraction >= 1.0:
                                    last_reported = fraction
                                    on_progress(fraction)
                    if received <= 0:
                        raise DouyinError("抖音返回了空音轨")
                return target
            except Exception as exc:
                errors.append(str(exc)[:200])
                try:
                    target.unlink(missing_ok=True)
                except Exception:
                    pass
    raise DouyinError("无法下载抖音音轨：" + ("；".join(errors[-3:]) or "没有可用地址"))
