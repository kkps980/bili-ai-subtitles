"""Write the text-only transcript pack.

Only text is written to the output directory: the readable transcript, SRT/VTT
subtitle files, and a small manifest with counts and hashes. Downloaded audio
stays in a temporary work directory and is removed after transcription.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from captioner import to_srt, to_vtt
from videopack import TEXT_SCHEMA, __version__
from videopack.transcribe import TranscriptionResult, low_confidence_segments


def format_clock(seconds: float) -> str:
    seconds = max(0.0, float(seconds or 0))
    if seconds >= 3600:
        return f"{int(seconds // 3600)}:{int(seconds % 3600) // 60:02d}:{int(seconds % 60):02d}"
    return f"{int(seconds // 60):02d}:{int(seconds % 60):02d}"


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not text.endswith("\n"):
        text += "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def plain_text(result: TranscriptionResult) -> str:
    """All recognized subtitle lines, without metadata or timestamps."""
    lines = [str(cue.get("text", "")).strip() for cue in result.cues]
    return "\n".join(line for line in lines if line)


def file_manifest(out_dir: Path) -> list[dict[str, Any]]:
    files: list[dict[str, Any]] = []
    for path in sorted(out_dir.rglob("*")):
        if not path.is_file() or path.name == "manifest.json":
            continue
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        files.append(
            {
                "path": path.relative_to(out_dir).as_posix(),
                "bytes": path.stat().st_size,
                "sha256": digest.hexdigest(),
            }
        )
    return files


def write_text_pack(
    out_dir: Path,
    metadata: dict[str, Any],
    result: TranscriptionResult,
    *,
    generated_at: str,
    settings: dict[str, Any] | None = None,
    elapsed_seconds: float = 0.0,
    low_threshold: float = -0.8,
) -> dict[str, Any]:
    """Write transcript.txt, transcript.srt, transcript.vtt and manifest.json."""
    text = plain_text(result)
    _write_text(out_dir / "transcript.txt", text or "（没有识别出语音内容）")
    _write_text(out_dir / "transcript.srt", to_srt(result.cues))
    _write_text(out_dir / "transcript.vtt", to_vtt(result.cues))

    duration = float(metadata.get("duration") or result.duration or 0)
    speech_start = min((float(cue["start"]) for cue in result.cues), default=None)
    speech_end = max((float(cue["end"]) for cue in result.cues), default=0.0)
    low = low_confidence_segments(result)
    manifest = {
        "schema": TEXT_SCHEMA,
        "toolVersion": __version__,
        "generatedAt": generated_at,
        "source": {
            "originalUrl": metadata.get("originalUrl"),
            "webpageUrl": metadata.get("webpageUrl"),
            "id": metadata.get("id"),
            "extractor": metadata.get("extractor"),
            "title": metadata.get("title"),
            "uploader": metadata.get("uploader"),
            "duration": duration,
        },
        "settings": settings or {},
        "textFile": "transcript.txt",
        "subtitleFiles": ["transcript.srt", "transcript.vtt"],
        "transcript": {
            "rawSegmentCount": len(result.rawSegments),
            "cueCount": len(result.cues),
            "characterCount": len(text.replace("\n", "")),
            "coveredStart": speech_start,
            "coveredEnd": round(speech_end, 3),
            "duration": result.duration,
            "coverageRatio": round(min(1.0, speech_end / duration), 4) if duration > 0 else None,
            "languageDetected": result.languageDetected,
            "languageProbability": result.languageProbability,
            "model": result.model,
            "device": result.device,
            "computeType": result.computeType,
            "elapsedSeconds": result.elapsedSeconds,
            "lowConfidenceThreshold": low_threshold,
            "lowConfidenceSegmentCount": len(low),
            "lowConfidenceSegmentIds": low,
        },
        "files": file_manifest(out_dir),
        "elapsedSeconds": round(elapsed_seconds, 2),
    }
    _write_json(out_dir / "manifest.json", manifest)
    return manifest


def iso_now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")
