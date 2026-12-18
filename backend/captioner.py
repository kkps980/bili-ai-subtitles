"""Turn word/segment timestamps into short, readable subtitle cues.

The speech model works on up to 30 second windows. That is too much text for
one subtitle line, so cues are split by visual width and duration while
preserving the word-level timestamps that faster-whisper produces.
"""
from __future__ import annotations

import math
import re
import unicodedata
from typing import Any, Iterable

MAX_WEIGHT = 18.0
MAX_DURATION = 6.5
SOFT_BOUNDARY_WEIGHT = 8.5
STRONG_PUNCT = set("。！？!?…")
SOFT_PUNCT = set("，,、；;：:")
CLOSING_PUNCT = set("”’\"'）)]】》」』")
CJK_RE = r"\u2e80-\u9fff\uf900-\ufaff"


def _character_weight(ch: str) -> float:
    if ch.isspace():
        return 0.32
    code = ord(ch)
    if code < 128:
        return 0.56
    if code >= 0x2E80 or unicodedata.east_asian_width(ch) in ("W", "F"):
        return 1.0
    return 0.65


def _text_weight(text: str) -> float:
    return sum(_character_weight(ch) for ch in text)


def _clean_text(raw: str) -> str:
    text = raw.replace("\u00a0", " ").replace("\r", " ").replace("\n", " ")
    text = re.sub(r"[ \t]+", " ", text)
    # Whisper sometimes emits a space before every Chinese word. Those spaces
    # should not become visible gaps; keep spaces around Latin words (Kubernetes etc.).
    text = re.sub(rf"(?<=[{CJK_RE}])\s+(?=[{CJK_RE}])", "", text)
    text = re.sub(rf"(?<=[{CJK_RE}])\s+(?=[，。！？、；：）》」』】”’])", "", text)
    text = re.sub(r"\s+([，。！？、；：）》」』】”’])", r"\1", text)
    text = re.sub(r"([（《「『【“‘])\s+", r"\1", text)
    return text.strip()


def _get(value: Any, key: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(key, default)
    return getattr(value, key, default)


def _number(value: Any, fallback: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    return number if math.isfinite(number) else fallback


def _make_chunk(words: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not words:
        return None
    text = _clean_text("".join(str(w["text"]) for w in words))
    if not text:
        return None
    start = min(float(w["start"]) for w in words)
    end = max(float(w["end"]) for w in words)
    if end <= start:
        end = start + 0.24
    return {"start": round(start, 3), "end": round(end, 3), "text": text}


def _split_text_fallback(segment: Any, language: str | None = None) -> list[dict[str, Any]]:
    """Fallback for models/results without word timestamps."""
    text = _clean_text(str(_get(segment, "text", "") or ""))
    if not text:
        return []
    start = _number(_get(segment, "start", 0), 0.0)
    end = _number(_get(segment, "end", start + 0.24), start + 0.24)
    if end <= start:
        end = start + 0.24
    total_weight = max(0.01, _text_weight(text))
    pieces: list[str] = []
    current = ""
    current_weight = 0.0

    def flush() -> None:
        nonlocal current, current_weight
        cleaned = current.strip()
        if cleaned:
            pieces.append(cleaned)
        current = ""
        current_weight = 0.0

    for index, ch in enumerate(text):
        w = _character_weight(ch)
        if current and current_weight + w > MAX_WEIGHT:
            # Prefer splitting at the last punctuation in the current chunk.
            match = list(re.finditer(r"[，,、；;：:。！？!?…]", current))
            if match and match[-1].start() >= len(current) * 0.45:
                cut = match[-1].end()
                remainder = current[cut:]
                current = current[:cut]
                flush()
                current = remainder
                current_weight = _text_weight(remainder)
            else:
                flush()
        current += ch
        current_weight += w
        if ch in STRONG_PUNCT or ch in SOFT_PUNCT:
            next_ch = text[index + 1] if index + 1 < len(text) else ""
            if next_ch and next_ch in CLOSING_PUNCT:
                continue
            if ch in STRONG_PUNCT or current_weight >= SOFT_BOUNDARY_WEIGHT:
                flush()
    flush()
    if not pieces:
        return [{"start": round(start, 3), "end": round(end, 3), "text": text}]

    weights = [max(0.01, _text_weight(piece)) for piece in pieces]
    total = sum(weights)
    cursor = start
    duration = end - start
    cues: list[dict[str, Any]] = []
    for index, piece in enumerate(pieces):
        piece_end = end if index == len(pieces) - 1 else cursor + duration * weights[index] / total
        piece_end = max(piece_end, cursor + 0.08)
        cues.append({"start": round(cursor, 3), "end": round(piece_end, 3), "text": piece})
        cursor = piece_end
    return cues


def cues_from_segment(segment: Any, language: str | None = None) -> list[dict[str, Any]]:
    """Convert one faster-whisper Segment into one or more subtitle cues."""
    raw_words = _get(segment, "words", None) or []
    seg_start = _number(_get(segment, "start", 0), 0.0)
    seg_end = _number(_get(segment, "end", seg_start + 0.24), seg_start + 0.24)
    words: list[dict[str, Any]] = []
    for item in raw_words:
        text = _get(item, "word", None)
        if text is None:
            text = _get(item, "text", "")
        text = str(text or "")
        if not text.strip():
            continue
        w_start = _number(_get(item, "start", None), seg_start)
        w_end = _number(_get(item, "end", None), None if _get(item, "end", None) is None else seg_end)
        if w_end is None or not math.isfinite(w_end):
            w_end = seg_end
        w_start = min(max(w_start, seg_start if seg_start >= 0 else 0), max(seg_end, seg_start + 0.01))
        w_end = max(w_end, w_start + 0.02)
        words.append({"start": w_start, "end": w_end, "text": text})

    if not words:
        return _split_text_fallback(segment, language)

    chunks: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []
    current_weight = 0.0

    def flush() -> None:
        nonlocal current, current_weight
        chunk = _make_chunk(current)
        if chunk:
            chunks.append(chunk)
        current = []
        current_weight = 0.0

    for index, word in enumerate(words):
        raw_piece = word["text"]
        width = _text_weight(raw_piece)
        would_exceed_text = bool(current) and current_weight + width > MAX_WEIGHT + 0.01
        would_exceed_time = bool(current) and word["end"] - current[0]["start"] > MAX_DURATION
        if would_exceed_text or would_exceed_time:
            flush()
        current.append(word)
        current_weight += width
        raw_stripped = raw_piece.rstrip()
        if not raw_stripped:
            continue
        last_char = raw_stripped[-1]
        next_raw = words[index + 1]["text"].lstrip() if index + 1 < len(words) else ""
        next_char = next_raw[:1]
        boundary = last_char in STRONG_PUNCT or (
            last_char in SOFT_PUNCT and current_weight >= SOFT_BOUNDARY_WEIGHT
        )
        if boundary and (not next_char or next_char not in CLOSING_PUNCT):
            flush()
    flush()
    return chunks


def finalize_cues(cues: Iterable[dict[str, Any]], duration: float | None = None) -> list[dict[str, Any]]:
    """Sort, de-duplicate and keep brief pauses from hiding a caption."""
    ordered = sorted(
        (dict(cue) for cue in cues if str(cue.get("text", "")).strip() and _number(cue.get("end"), 0) > _number(cue.get("start"), 0)),
        key=lambda cue: (float(cue["start"]), float(cue["end"])),
    )
    result: list[dict[str, Any]] = []
    seen_text: set[tuple[int, int, str]] = set()
    for cue in ordered:
        key = (int(round(float(cue["start"]) * 1000)), int(round(float(cue["end"]) * 1000)), str(cue["text"]).strip())
        if key in seen_text:
            continue
        seen_text.add(key)
        start = max(0.0, float(cue["start"]))
        end = max(start + 0.2, float(cue["end"]))
        item = {"start": round(start, 3), "end": round(end, 3), "text": str(cue["text"]).strip()}
        if duration and duration > 0:
            if start >= duration:
                continue
            item["end"] = min(item["end"], round(duration, 3))
        result.append(item)

    for index, cue in enumerate(result):
        end = float(cue["end"])
        if index + 1 < len(result):
            next_start = float(result[index + 1]["start"])
            gap = next_start - end
            if 0 < gap <= 1.0:
                end = next_start
            elif gap <= 0:
                # Overlapping windows can produce slight overlaps. Keep the
                # cue readable without cutting it at a sub-100ms boundary.
                end = max(end, min(float(cue["start"]) + 0.3, next_start)) if next_start > float(cue["start"]) else end
        else:
            end = end + 0.45
        if duration and duration > 0:
            end = min(end, max(float(cue["start"]) + 0.05, duration))
        cue["end"] = round(max(end, float(cue["start"]) + 0.05), 3)
    return result


def _format_time(seconds: float, decimal: str = ".") -> str:
    seconds = max(0.0, float(seconds))
    total_ms = int(round(seconds * 1000))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{decimal}{millis:03d}"


def to_srt(cues: Iterable[dict[str, Any]]) -> str:
    blocks = []
    for index, cue in enumerate(cues, 1):
        blocks.append(
            f"{index}\n{_format_time(cue['start'], ',')} --> {_format_time(cue['end'], ',')}\n{cue['text']}\n"
        )
    return "\n".join(blocks)


def to_vtt(cues: Iterable[dict[str, Any]]) -> str:
    lines = ["WEBVTT", ""]
    for cue in cues:
        lines.append(f"{_format_time(cue['start'])} --> {_format_time(cue['end'])}")
        lines.append(str(cue["text"]))
        lines.append("")
    return "\n".join(lines)


def format_clock(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"
