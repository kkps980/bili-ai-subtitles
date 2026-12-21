"""Visual extraction: change-aware keyframes, local OCR, and screen timeline.

A video is not just its audio. This module samples the video stream once per
second, keeps representative frames (scene changes + periodic anchors), and
runs local OCR so on-screen slides/code remain available in the content pack.
"""
from __future__ import annotations

import difflib
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable


class VisualExtractionError(RuntimeError):
    pass


@dataclass
class Keyframe:
    index: int
    time: float
    path: str
    width: int
    height: int
    score: float = 0.0
    reason: str = "changed"
    ocrLines: list[dict[str, Any]] = field(default_factory=list)
    ocrText: str = ""
    ocrError: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _frame_time(frame: Any, fallback: float) -> float:
    t = getattr(frame, "time", None)
    if t is None:
        return fallback
    try:
        return float(t)
    except (TypeError, ValueError):
        return fallback


def extract_keyframes(
    video_path: str | Path,
    frames_dir: Path,
    *,
    duration_hint: float = 0.0,
    max_frames: int = 60,
    sample_interval: float = 1.0,
    min_gap: float = 1.5,
    max_gap: float = 16.0,
    change_threshold: float = 0.015,
    on_progress: Callable[[float, float, int], None] | None = None,
) -> list[Keyframe]:
    """Decode at ~sample_interval and save representative frames as JPEG.

    The novelty score compares each sampled frame to the last saved frame
    (downscaled grayscale). Frames are saved when enough pixels changed after
    min_gap, or at least every max_gap seconds as a coverage anchor. At most
    max_frames are returned (highest-novelty frames plus first/last).
    """
    try:
        import av
        import cv2
        import numpy as np
        from PIL import Image
    except Exception as exc:  # pragma: no cover - import failure is environment-specific
        raise VisualExtractionError(
            "缺少视频画面提取依赖（PyAV / OpenCV / Pillow / NumPy）。请安装 requirements-extract.txt。"
        ) from exc

    frames_dir.mkdir(parents=True, exist_ok=True)
    sample_interval = max(0.25, float(sample_interval))
    try:
        container = av.open(str(video_path))
    except Exception as exc:
        raise VisualExtractionError(f"无法打开下载的视频文件：{exc}") from exc

    frames: list[Keyframe] = []
    try:
        if not container.streams.video:
            raise VisualExtractionError("下载的视频里没有视频流，无法提取画面")
        stream = container.streams.video[0]
        stream.thread_type = "AUTO"
        duration = float(duration_hint or 0.0)
        if container.duration:
            duration = max(duration, float(container.duration) / float(av.time_base))
        fps_guess = float(stream.average_rate or 25.0)
        next_sample = 0.0
        frame_counter = 0
        next_progress = 0.0
        last_reference = None
        last_saved_t = -1e9
        saved_index = 0

        for frame in container.decode(stream):
            fallback_t = frame_counter / fps_guess
            frame_counter += 1
            t = _frame_time(frame, fallback_t)
            if t + 0.02 < next_sample:
                continue
            while next_sample <= t + 0.02:
                next_sample += sample_interval
            # If the decoder lagged severely (e.g. very low fps), do not loop forever.
            if next_sample < t:
                next_sample = t + sample_interval

            rgb = frame.to_ndarray(format="rgb24")
            if rgb.ndim != 3 or rgb.shape[0] < 2 or rgb.shape[1] < 2:
                continue
            height, width = rgb.shape[:2]
            gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
            from PIL import Image as _Image
            small = cv2.resize(gray, (96, 54), interpolation=cv2.INTER_AREA).astype(np.int16)
            if last_reference is None:
                score, reason = 1.0, "first"
            else:
                delta = np.abs(small - last_reference)
                changed_fraction = float(np.mean(delta > 18))
                mean_delta = float(np.mean(delta)) / 255.0
                score = max(changed_fraction, mean_delta * 2.0)
            elapsed = t - last_saved_t
            should_save = (
                last_reference is None
                or (elapsed >= min_gap and score >= change_threshold)
                or elapsed >= max_gap
            )
            if should_save:
                saved_index += 1
                filename = f"frame_{saved_index:04d}_{t:07.2f}s.jpg"
                target = frames_dir / filename
                image = Image.fromarray(rgb)
                max_width = 1280
                if width > max_width:
                    new_height = max(1, int(round(height * max_width / width)))
                    image = image.resize((max_width, new_height), Image.Resampling.LANCZOS)
                image.save(target, "JPEG", quality=88, optimize=True)
                if score >= change_threshold and elapsed >= min_gap:
                    reason = "changed"
                elif elapsed >= max_gap:
                    reason = "periodic"
                else:
                    reason = "first"
                frames.append(
                    Keyframe(
                        index=saved_index,
                        time=round(t, 3),
                        path=f"frames/{filename}",
                        width=int(width),
                        height=int(height),
                        score=round(float(score), 4),
                        reason=reason,
                    )
                )
                last_reference = small
                last_saved_t = t
            if on_progress is not None and t >= next_progress:
                next_progress = t + 2.0
                on_progress(min(t, duration or t), duration or t, len(frames))
    finally:
        container.close()

    if not frames:
        raise VisualExtractionError("视频解码后没有取得任何画面帧")
    if len(frames) > max(2, int(max_frames)):
        frames = _thin_frames(frames, max(2, int(max_frames)), frames_dir)
    return frames


def _thin_frames(frames: list[Keyframe], max_frames: int, frames_dir: Path) -> list[Keyframe]:
    """Keep the first/last and the most novel frames when there are too many."""
    n = len(frames)
    interior = list(range(1, n - 1))
    interior.sort(key=lambda i: frames[i].score, reverse=True)
    keep = set(interior[: max(0, max_frames - 2)])
    keep.update({0, n - 1})
    kept = [frames[i] for i in sorted(keep)]
    kept_paths = {f.path for f in kept}
    for frame in frames:
        if frame.path not in kept_paths:
            target = (frames_dir.parent / frame.path).resolve()
            if target.parent == frames_dir.resolve() and target.exists():
                target.unlink()
    for i, frame in enumerate(kept, 1):
        frame.index = i
    return kept


# -------------------------------------------------------------------- OCR ----

def group_ocr_lines(raw_result: Any, min_score: float = 0.3) -> tuple[list[dict[str, Any]], str]:
    """Group RapidOCR boxes into reading-order lines.

    Returns (line records with boxes/scores, full text). The raw boxes are
    preserved so callers can audit OCR quality.
    """
    if not raw_result:
        return [], ""
    entries: list[dict[str, Any]] = []
    for item in raw_result:
        try:
            box, text, score = item[0], str(item[1]).strip(), float(item[2])
        except Exception:
            continue
        if not text or score < min_score:
            continue
        try:
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
        except Exception:
            continue
        if not xs or not ys:
            continue
        x0, x1 = min(xs), max(xs)
        y0, y1 = min(ys), max(ys)
        entries.append(
            {
                "text": re.sub(r"\s+", " ", text).strip(),
                "score": round(score, 4),
                "box": [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)],
                "cx": (x0 + x1) / 2.0,
                "cy": (y0 + y1) / 2.0,
                "height": max(1.0, y1 - y0),
            }
        )
    entries.sort(key=lambda e: (e["cy"], e["box"][0]))
    rows: list[list[dict[str, Any]]] = []
    for entry in entries:
        placed = False
        for row in rows:
            overlap = min(entry["cy"] + entry["height"] / 2, max(e["cy"] + e["height"] / 2 for e in row)) - max(
                entry["cy"] - entry["height"] / 2, min(e["cy"] - e["height"] / 2 for e in row)
            )
            if overlap > 0.45 * min(entry["height"], min(e["height"] for e in row)):
                row.append(entry)
                placed = True
                break
        if not placed:
            rows.append([entry])
    rows.sort(key=lambda row: min(e["cy"] for e in row))
    lines: list[dict[str, Any]] = []
    for row in rows:
        row.sort(key=lambda e: e["box"][0])
        text = " ".join(e["text"] for e in row).strip()
        if not text:
            continue
        lines.append(
            {
                "text": text,
                "score": round(sum(e["score"] for e in row) / len(row), 4),
                "box": [
                    round(min(e["box"][0] for e in row), 1),
                    round(min(e["box"][1] for e in row), 1),
                    round(max(e["box"][2] for e in row), 1),
                    round(max(e["box"][3] for e in row), 1),
                ],
                "boxes": [e["box"] for e in row],
            }
        )
    return lines, "\n".join(line["text"] for line in lines)


def run_ocr(
    frames: list[Keyframe],
    out_root: Path,
    *,
    min_score: float = 0.3,
    on_progress: Callable[[int, int, int], None] | None = None,
) -> str | None:
    """Run RapidOCR over keyframes in-place and return an error string if unavailable."""
    try:
        from rapidocr_onnxruntime import RapidOCR
    except Exception as exc:
        message = f"未安装 RapidOCR，已保留关键帧但跳过屏幕文字：{exc}"
        for frame in frames:
            frame.ocrError = message
        return message

    try:
        ocr = RapidOCR()
    except Exception as exc:
        message = f"OCR 引擎初始化失败：{exc}"
        for frame in frames:
            frame.ocrError = message
        return message

    for pos, frame in enumerate(frames, 1):
        try:
            result, _elapse = ocr(str(out_root / frame.path))
            lines, text = group_ocr_lines(result, min_score=min_score)
            frame.ocrLines = lines
            frame.ocrText = text
            frame.ocrError = None
        except Exception as exc:
            frame.ocrError = f"OCR 失败：{exc}"
            frame.ocrLines = []
            frame.ocrText = ""
        if on_progress is not None:
            on_progress(pos, len(frames), len(frame.ocrLines))
    return None


def _normalize_for_similarity(text: str) -> str:
    return re.sub(r"[\s\W_]+", "", text.lower(), flags=re.UNICODE)


def build_screen_segments(frames: list[Keyframe], duration: float, similarity: float = 0.88) -> list[dict[str, Any]]:
    """Collapse consecutive keyframes whose OCR text is essentially the same.

    Each distinct on-screen state keeps the timestamp and image of its first
    keyframe. Empty-OCR frames remain in the raw contact sheet but do not
    create fake "blank screen" entries in screen-text.md.
    """
    segments: list[dict[str, Any]] = []
    for frame in frames:
        text = (frame.ocrText or "").strip()
        if not text:
            continue
        norm = _normalize_for_similarity(text)
        if segments and segments[-1].get("_norm") == norm:
            segments[-1]["end"] = round(frame.time, 3)
            continue
        merged = False
        if segments:
            previous = segments[-1]
            if difflib.SequenceMatcher(None, previous.get("_norm", ""), norm).ratio() >= similarity:
                previous["end"] = round(frame.time, 3)
                merged = True
        if merged:
            continue
        segments.append(
            {
                "start": round(frame.time, 3),
                "end": round(frame.time, 3),
                "text": text,
                "image": frame.path,
                "avgOcrScore": round(sum(line["score"] for line in frame.ocrLines) / max(1, len(frame.ocrLines)), 3),
                "_norm": norm,
            }
        )
    for i, segment in enumerate(segments):
        end = segments[i + 1]["start"] if i + 1 < len(segments) else (duration or segment["start"])
        segment["end"] = round(max(segment["start"], float(end)), 3)
        segment.pop("_norm", None)
        segment["index"] = i + 1
    return segments


# ------------------------------------------------------------- contact sheet -

def _load_font(size: int):
    from PIL import ImageFont

    for candidate in (
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        try:
            return ImageFont.truetype(candidate, size)
        except Exception:
            continue
    return ImageFont.load_default()


def make_contact_sheet(frames: list[Keyframe], out_root: Path, max_tiles: int = 60, columns: int = 4) -> str | None:
    """Make an overview image with timestamp labels; returns relative path."""
    if not frames:
        return None
    from PIL import Image, ImageDraw

    selected = frames[:max_tiles]
    thumb_width = 320
    padding = 12
    label_height = 26

    cells: list[Image.Image] = []
    for frame in selected:
        try:
            image = Image.open(out_root / frame.path).convert("RGB")
        except Exception:
            continue
        ratio = thumb_width / max(1, image.width)
        thumb = image.resize((thumb_width, max(1, int(round(image.height * ratio)))), Image.Resampling.LANCZOS)
        cell = Image.new("RGB", (thumb_width, thumb.height + label_height), (22, 24, 30))
        cell.paste(thumb, (0, 0))
        draw = ImageDraw.Draw(cell)
        font = _load_font(14)
        draw.text((6, thumb.height + 4), f"{frame.index:02d}  {format_clock(frame.time)}", font=font, fill=(235, 240, 250))
        cells.append(cell)
    if not cells:
        return None
    cell_height = max(c.height for c in cells)
    rows = (len(cells) + columns - 1) // columns
    sheet = Image.new(
        "RGB",
        (columns * thumb_width + (columns + 1) * padding, rows * cell_height + (rows + 1) * padding),
        (14, 16, 22),
    )
    for i, cell in enumerate(cells):
        x = padding + (i % columns) * (thumb_width + padding)
        y = padding + (i // columns) * (cell_height + padding)
        sheet.paste(cell, (x, y))
    target = out_root / "frames" / "contact_sheet.jpg"
    sheet.save(target, "JPEG", quality=86, optimize=True)
    return "frames/contact_sheet.jpg"


def format_clock(seconds: float) -> str:
    seconds = max(0, int(float(seconds or 0)))
    if seconds >= 3600:
        return f"{seconds // 3600}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"
    return f"{seconds // 60:02d}:{seconds % 60:02d}"
