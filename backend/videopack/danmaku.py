"""Bilibili danmaku (bullet-comment) archival.

Retrieves the platform's protobuf danmaku segments without sampling or
filtering, keeps each raw response byte-for-byte, and writes a parsed JSONL +
a human-readable Markdown copy. Bilibili may cap what its web API returns to
anonymous clients for popular videos; the discrepancy is recorded instead of
silently pretending the dump is complete.
"""
from __future__ import annotations

import json
import math
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from videopack.visuals import format_clock

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)
BILI_VIEW_API = "https://api.bilibili.com/x/web-interface/view"
BILI_DM_VIEW = "https://api.bilibili.com/x/v2/dm/web/view"
BILI_DM_SEG = "https://api.bilibili.com/x/v2/dm/web/seg.so"


@dataclass
class DanmakuResult:
    available: bool = False
    skipped: bool = False
    error: str | None = None
    bvid: str | None = None
    aid: int | None = None
    cid: int | None = None
    page: int | None = None
    part: str = ""
    statDanmaku: int | None = None
    apiReportedCount: int | None = None
    state: int | None = None
    pageSizeMs: int | None = None
    maxPages: int | None = None
    expectedSegments: int = 0
    fetchedSegments: int = 0
    failedSegments: list[int] = field(default_factory=list)
    emptySegments: list[int] = field(default_factory=list)
    entries: list[dict[str, Any]] = field(default_factory=list)
    duplicateCount: int = 0
    rawBytesTotal: int = 0
    segmentFiles: list[dict[str, Any]] = field(default_factory=list)
    specialFiles: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        unique = len(self.entries)
        retrieved_all_segments = (
            self.expectedSegments > 0
            and self.fetchedSegments >= self.expectedSegments
            and not self.failedSegments
        )
        api_shortfall = None
        api_coverage = None
        if self.available and self.apiReportedCount is not None:
            api_shortfall = max(0, int(self.apiReportedCount) - unique)
            api_coverage = round(min(1.0, unique / self.apiReportedCount), 4) if self.apiReportedCount > 0 else None
        return {
            "available": self.available,
            "skipped": self.skipped,
            "error": self.error,
            "warnings": self.warnings,
            "bvid": self.bvid,
            "aid": self.aid,
            "cid": self.cid,
            "page": self.page,
            "part": self.part,
            "apiReportedCount": self.apiReportedCount,
            "videoStatDanmakuAllParts": self.statDanmaku,
            "apiCountCoverage": api_coverage,
            "apiCountShortfall": api_shortfall,
            "apiState": self.state,
            "pageSizeMs": self.pageSizeMs,
            "maxPages": self.maxPages,
            "expectedSegments": self.expectedSegments,
            "fetchedSegments": self.fetchedSegments,
            "failedSegments": self.failedSegments,
            "emptySegments": self.emptySegments,
            "uniqueCount": unique,
            "duplicateCount": self.duplicateCount,
            "rawBytes": self.rawBytesTotal,
            "segmentFiles": self.segmentFiles,
            "specialFiles": self.specialFiles,
            "retrievedAllRequestedSegments": retrieved_all_segments,
            "note": (
                "danmaku.jsonl / danmaku.md 保存了分段接口返回的每一条弹幕，按 dmid 去重，不按关键词/时间/热度筛选。"
                " 匿名请求时B站可能只返回热门视频弹幕池的一部分；apiReportedCount 是该分P弹幕接口声明的数量，"
                "若 uniqueCount 小于它则差额见 apiCountShortfall；videoStatDanmakuAllParts 是整条稿件（可能合计多个分P）的统计，"
                "不能直接当作当前分P应有数量。原始 protobuf 保存在 raw/danmaku/ 以便复核。"
            ),
        }


class DanmakuError(RuntimeError):
    pass


# -------------------------------------------------------------- protobuf wire

def _read_varint(data: bytes, pos: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while True:
        if pos >= len(data):
            raise ValueError("truncated protobuf varint")
        byte = data[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if byte < 0x80:
            return result, pos
        shift += 7
        if shift > 70:
            raise ValueError("protobuf varint too long")


def parse_fields(data: bytes) -> list[tuple[int, int, Any]]:
    """Minimal protobuf wire decoder. Unknown fields are preserved by raw bytes."""
    entries: list[tuple[int, int, Any]] = []
    pos = 0
    length = len(data)
    while pos < length:
        key, pos = _read_varint(data, pos)
        field_no, wire = key >> 3, key & 7
        if field_no == 0:
            raise ValueError("invalid protobuf field number 0")
        if wire == 0:
            value, pos = _read_varint(data, pos)
        elif wire == 1:
            if pos + 8 > length:
                raise ValueError("truncated fixed64")
            value = data[pos : pos + 8]
            pos += 8
        elif wire == 2:
            size, pos = _read_varint(data, pos)
            if pos + size > length:
                raise ValueError("truncated length-delimited field")
            value = data[pos : pos + size]
            pos += size
        elif wire == 5:
            if pos + 4 > length:
                raise ValueError("truncated fixed32")
            value = data[pos : pos + 4]
            pos += 4
        else:
            raise ValueError(f"unsupported wire type {wire}")
        entries.append((field_no, wire, value))
    return entries


def _text(value: Any) -> str:
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode("utf-8", errors="replace")
    return str(value)


def decode_dm_seg(data: bytes) -> list[dict[str, Any]]:
    """Decode one DmSegMobileReply into DanmakuElem dicts."""
    out: list[dict[str, Any]] = []
    for field_no, wire, value in parse_fields(data):
        if field_no != 1 or wire != 2:
            continue
        item: dict[str, Any] = {}
        extra: dict[str, Any] = {}
        for f, w, v in parse_fields(value):
            if f == 1 and w == 0:
                item["dmid"] = str(v)
            elif f == 2 and w == 0:
                item["progressMs"] = int(v)
            elif f == 3 and w == 0:
                item["mode"] = int(v)
            elif f == 4 and w == 0:
                item["fontsize"] = int(v)
            elif f == 5 and w == 0:
                item["color"] = int(v)
            elif f == 6 and w == 2:
                item["midHash"] = _text(v)
            elif f == 7 and w == 2:
                item["content"] = _text(v)
            elif f == 8 and w == 0:
                item["ctime"] = int(v)
            elif f == 9 and w == 0:
                item["weight"] = int(v)
            elif f == 10 and w == 2:
                item["action"] = _text(v)
            elif f == 11 and w == 0:
                item["pool"] = int(v)
            elif f == 12 and w == 2:
                item["idStr"] = _text(v)
            elif f == 13 and w == 0:
                item["attr"] = int(v)
            elif f == 22 and w == 2:
                item["animation"] = _text(v)
            elif f == 24 and w == 2:
                # DmColorful: type = field 1 (enum), src = field 2 (string)
                colorful: dict[str, Any] = {}
                try:
                    for cf, cw, cv in parse_fields(v):
                        if cf == 1 and cw == 0:
                            colorful["type"] = int(cv)
                        elif cf == 2 and cw == 2:
                            colorful["src"] = _text(cv)
                except Exception:
                    pass
                if colorful:
                    item["colorful"] = colorful
            else:
                # Keep numeric extras (new fields added by Bilibili) without
                # pretending to know their semantics. Raw bytes are on disk.
                if w == 0:
                    extra[str(f)] = int(v)
                elif w == 2 and len(v) <= 256:
                    try:
                        extra[str(f)] = bytes(v).decode("utf-8")
                    except Exception:
                        extra[str(f)] = bytes(v).hex()
        if not item:
            continue
        if "dmid" not in item:
            item["dmid"] = item.get("idStr", "")
        if not item.get("idStr"):
            item["idStr"] = item["dmid"]
        item.setdefault("progressMs", 0)
        item.setdefault("fontsize", 0)
        item.setdefault("color", 0)
        item.setdefault("ctime", 0)
        item.setdefault("pool", 0)
        item.setdefault("attr", 0)
        item["timeSec"] = round(item.get("progressMs", 0) / 1000.0, 3)
        color = item.get("color")
        if isinstance(color, int):
            item["colorHex"] = f"#{color & 0xFFFFFF:06x}"
        if extra:
            item["extraFields"] = extra
        out.append(item)
    return out


def decode_dm_view(data: bytes) -> dict[str, Any]:
    """Decode the small, relevant subset of DmWebViewReply."""
    result: dict[str, Any] = {"state": None, "count": None, "pageSize": None, "maxPages": None, "specialDms": []}
    for field_no, wire, value in parse_fields(data):
        if field_no == 1 and wire == 0:
            result["state"] = int(value)
        elif field_no == 4 and wire == 2:
            for f, w, v in parse_fields(value):
                if f == 1 and w == 0:
                    result["pageSize"] = int(v)
                elif f == 2 and w == 0:
                    result["maxPages"] = int(v)
        elif field_no == 6 and wire == 2:
            result["specialDms"].append(_text(value))
        elif field_no == 8 and wire == 0:
            result["count"] = int(value)
    return result


# --------------------------------------------------------------------- HTTP ---

def _cookie_header() -> str | None:
    """Optional read-only cookie override for higher danmaku coverage.

    Set BILI_SESSDATA in the environment (never pass via CLI history and never
    write it into the content pack). Without it the public anonymous API is
    used.
    """
    sess = os.environ.get("BILI_SESSDATA", "").strip()
    if not sess:
        return None
    return f"SESSDATA={sess}"


def _request(url: str, timeout: float = 30.0) -> bytes:
    headers = {
        "User-Agent": USER_AGENT,
        "Referer": "https://www.bilibili.com/",
        "Accept": "*/*",
    }
    cookie = _cookie_header()
    if cookie:
        headers["Cookie"] = cookie
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _request_json(url: str) -> tuple[dict[str, Any], bytes]:
    data = _request(url)
    try:
        parsed = json.loads(data)
    except Exception as exc:
        raise DanmakuError(f"B站接口返回了无效 JSON：{exc}") from exc
    if parsed.get("code") != 0:
        raise DanmakuError(f"B站接口错误 {parsed.get('code')}: {parsed.get('message')}")
    return parsed["data"], data


def _target_from_url_or_metadata(url: str, metadata: dict[str, Any]) -> tuple[str | None, int]:
    """Return (video id like BV.../av..., page number) or (None, 1)."""
    candidates = [url, metadata.get("originalUrl") or "", metadata.get("webpageUrl") or ""]
    for candidate in candidates:
        try:
            parsed = urllib.parse.urlparse(str(candidate))
            if not parsed.hostname or not re.search(r"(^|\.)bilibili\.com$", parsed.hostname, re.I):
                continue
            match = re.search(r"/video/(BV[0-9A-Za-z]{10}|av\d+)", parsed.path, re.I)
            if not match:
                continue
            raw_id = match.group(1)
            video_id = raw_id if raw_id.startswith("BV") else "av" + raw_id[2:]
            page_raw = urllib.parse.parse_qs(parsed.query).get("p", ["1"])[0]
            try:
                page = max(1, int(page_raw))
            except (TypeError, ValueError):
                page = 1
            return video_id, page
        except Exception:
            continue
    return None, 1


def collect_bilibili_danmaku(
    url: str,
    metadata: dict[str, Any],
    out_dir: Path,
    *,
    skip: bool = False,
) -> DanmakuResult:
    """Fetch every danmaku segment offered by Bilibili's public web API.

    This never raises for network/API problems: the failure is returned in the
    result so the rest of the content pack can still be generated and the
    missing raw data is visible in the README/manifest.
    """
    result = DanmakuResult()
    if skip:
        result.skipped = True
        result.error = None
        return result
    video_id, page_no = _target_from_url_or_metadata(url, metadata)
    if not video_id:
        result.error = "未识别为B站普通视频链接，未获取弹幕"
        return result
    result.page = page_no
    result.bvid = video_id if video_id.startswith("BV") else None
    try:
        query = {"bvid": video_id} if video_id.startswith("BV") else {"aid": video_id[2:]}
        view_json, view_bytes = _request_json(BILI_VIEW_API + "?" + urllib.parse.urlencode(query))
        result.aid = int(view_json.get("aid") or 0) or None
        result.bvid = str(view_json.get("bvid") or result.bvid or "")
        pages = view_json.get("pages") or []
        selected = None
        for p in pages:
            try:
                if int(p.get("page")) == page_no:
                    selected = p
                    break
            except Exception:
                continue
        if selected is None:
            if page_no == 1 and view_json.get("cid"):
                selected = {"cid": view_json.get("cid"), "page": 1, "part": view_json.get("title", "")}
            else:
                raise DanmakuError(f"在视频里找不到第 {page_no} 个分P")
        result.cid = int(selected.get("cid") or 0) or None
        result.part = str(selected.get("part") or "")
        if not result.cid:
            raise DanmakuError("视频元数据里没有 cid，无法请求弹幕")
        stat = view_json.get("stat") or {}
        try:
            result.statDanmaku = int(stat.get("danmaku")) if stat.get("danmaku") is not None else None
        except (TypeError, ValueError):
            result.statDanmaku = None
        raw_dir = out_dir / "raw" / "danmaku"
        raw_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "raw" / "bilibili_view.json").write_text(
            json.dumps(view_json, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        # DmWebViewReply: contains page size, per-video returned count and special BAS/code DANMAKU URLs.
        try:
            dm_view_bytes = _request(
                BILI_DM_VIEW + "?" + urllib.parse.urlencode({"type": 1, "oid": result.cid, "pid": result.aid or 0})
            )
            (raw_dir / "view.bin").write_bytes(dm_view_bytes)
            dm_view = decode_dm_view(dm_view_bytes)
        except Exception as exc:
            dm_view = {"state": None, "count": None, "pageSize": 360000, "maxPages": None, "specialDms": []}
            result.warnings.append(f"弹幕元数据请求失败，将按默认 6 分钟分段尝试：{exc}")
        result.state = dm_view.get("state")
        result.apiReportedCount = dm_view.get("count")
        result.pageSizeMs = dm_view.get("pageSize") or 360000
        result.maxPages = dm_view.get("maxPages")
        duration_ms = int(round(float(metadata.get("duration") or 0) * 1000))
        if duration_ms <= 0:
            duration_ms = pageSize_for_first_segment(selected) or result.pageSizeMs
        needed = max(1, int(math.ceil(duration_ms / max(1, int(result.pageSizeMs)))))
        if result.maxPages and result.maxPages > 0:
            needed = min(needed, int(result.maxPages))
        result.expectedSegments = needed
        entries_by_key: dict[str, dict[str, Any]] = {}
        raw_free = 0
        for index in range(1, needed + 1):
            q = urllib.parse.urlencode({"type": 1, "oid": result.cid, "pid": result.aid or 0, "segment_index": index})
            url_seg = BILI_DM_SEG + "?" + q
            data = b""
            try:
                data = _request(url_seg)
                result.fetchedSegments += 1
            except urllib.error.HTTPError as exc:
                if exc.code == 304:
                    result.fetchedSegments += 1
                    result.emptySegments.append(index)
                    continue
                result.failedSegments.append(index)
                result.warnings.append(f"弹幕分段 {index} 请求失败：HTTP {exc.code}")
                continue
            except Exception as exc:
                result.failedSegments.append(index)
                result.warnings.append(f"弹幕分段 {index} 请求失败：{exc}")
                continue
            if not data:
                result.emptySegments.append(index)
                continue
            seg_file = raw_dir / f"seg_{index:04d}.bin"
            seg_file.write_bytes(data)
            raw_free += len(data)
            try:
                elems = decode_dm_seg(data)
            except Exception as exc:
                result.warnings.append(f"弹幕分段 {index} 解码失败（原始字节已保存）：{exc}")
                elems = []
            result.segmentFiles.append({"path": seg_file.relative_to(out_dir).as_posix(), "bytes": len(data), "entries": len(elems)})
            for entry in elems:
                key = str(entry.get("idStr") or entry.get("dmid") or "")
                if not key:
                    key = json.dumps(entry, sort_keys=True, ensure_ascii=False)
                if key in entries_by_key:
                    result.duplicateCount += 1
                else:
                    entries_by_key[key] = entry
        result.rawBytesTotal = raw_free
        result.entries = sorted(entries_by_key.values(), key=lambda e: (int(e.get("progressMs") or 0), str(e.get("dmid") or "")))
        # Special (code/BAS) danmaku packages, if offered; save original bytes only.
        for idx, special_url in enumerate(dm_view.get("specialDms") or [], 1):
            try:
                parsed = urllib.parse.urlparse(special_url)
                if parsed.scheme != "https" or not re.search(r"(^|\.)(hdslb\.com|bilibili\.com)$", parsed.hostname or "", re.I):
                    result.warnings.append(f"已跳过非B站 CDN 的特殊弹幕包：{special_url[:100]}")
                    continue
                payload = _request(special_url)
                target = raw_dir / f"special_{idx:03d}.bin"
                target.write_bytes(payload)
                result.rawBytesTotal += len(payload)
                result.specialFiles.append({"path": target.relative_to(out_dir).as_posix(), "bytes": len(payload), "url": special_url})
            except Exception as exc:
                result.warnings.append(f"特殊弹幕包 {idx} 下载失败：{exc}")
        result.available = True
        result.error = None
        return result
    except DanmakuError as exc:
        result.available = False
        result.error = str(exc)
        return result
    except Exception as exc:
        result.available = False
        result.error = f"获取弹幕失败：{exc}"
        return result


def pageSize_for_first_segment(selected: dict[str, Any]) -> int | None:
    try:
        duration = float(selected.get("duration"))
        return int(round(duration * 1000))
    except (TypeError, ValueError):
        return None


def write_danmaku_artifacts(out_dir: Path, metadata: dict[str, Any], result: DanmakuResult) -> None:
    """Write danmaku.jsonl and danmaku.md (all retrieved entries, sorted by time)."""
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        "# B站弹幕全量原文（本次接口返回的全部条目）",
        "",
        f"- 来源：{metadata.get('webpageUrl') or metadata.get('originalUrl') or ''}",
        f"- 视频分P：第 {result.page or '?'} P {result.part or ''}".rstrip(),
        f"- 当前分P的B站弹幕接口声明数量：{result.apiReportedCount if result.apiReportedCount is not None else '未知'}；整条稿件的统计弹幕数：{result.statDanmaku if result.statDanmaku is not None else '未知'}（统计可能合计所有分P）",
        f"- 本次从分段接口取得：{len(result.entries)} 条（按 dmid 去重后；重复 {result.duplicateCount} 条）；请求 {result.expectedSegments} 段，成功 {result.fetchedSegments} 段",
        "- 原始 protobuf 字节保存在 `raw/danmaku/`；下面只是便于阅读的渲染版本，字段齐全的版本在 `danmaku.jsonl`。",
        "",
        "> 不按关键词、不按时间窗口、不按热度筛选；接口给多少就保存多少。B站对未登录请求的热门视频可能只返回弹幕池的一部分；如果这里取得的数量小于接口声明的当前分P数量（apiReportedCount），说明还有未取得的弹幕（可能受接口上限/历史池/删除影响），而不是本工具主动省略。整条稿件的统计数可能合计多个分P，仅作参考。",
        "",
    ]
    if result.error:
        lines.extend([f"> 本次未取得弹幕：{result.error}", ""])
    if result.warnings:
        lines.extend(["> 提示：" + "；".join(result.warnings), ""])
    if not result.entries:
        lines.append("（接口没有返回可解析的弹幕条目）")
        text = "\n".join(lines) + "\n"
    else:
        parts: list[str] = list(lines)
        current_minute: int | None = None
        for entry in result.entries:
            progress_ms = int(entry.get("progressMs") or 0)
            minute = progress_ms // 60000
            if minute != current_minute:
                current_minute = minute
                parts.extend([f"## {format_clock(progress_ms / 1000)}", ""])
            content = str(entry.get("content") or "").replace("\r", " ").replace("\n", " ")
            seconds = progress_ms // 1000
            mmss = f"{seconds // 60:02d}:{seconds % 60:02d}.{progress_ms % 1000:03d}"
            parts.append(f"- `{mmss}` {content}")
        text = "\n".join(parts) + "\n"
    (out_dir / "danmaku.md").write_text(text, encoding="utf-8", newline="\n")
    with (out_dir / "danmaku.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for entry in result.entries:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
