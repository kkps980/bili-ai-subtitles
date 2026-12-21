"""Local full-transcript transcription with word timestamps for extraction packs."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable

import config
from asr import AsrEngine
from captioner import cues_from_segment, finalize_cues

ProgressCallback = Callable[[float, float], None]  # processed seconds, total seconds


@dataclass
class TranscriptionResult:
    rawSegments: list[dict[str, Any]] = field(default_factory=list)
    cues: list[dict[str, Any]] = field(default_factory=list)
    languageDetected: str | None = None
    languageProbability: float | None = None
    duration: float = 0.0
    model: str = ""
    elapsedSeconds: float = 0.0
    loadSeconds: float | None = None
    device: str = "cpu"
    computeType: str = "int8"


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def transcribe_full(
    audio_path: str,
    language: str = "auto",
    *,
    duration_hint: float = 0.0,
    on_progress: ProgressCallback | None = None,
    on_loading: Callable[[], None] | None = None,
    engine: AsrEngine | None = None,
) -> TranscriptionResult:
    """Transcribe the full audio without summarization.

    The raw faster-whisper segments (including token probabilities and
    avg_logprob) are preserved in the result alongside short display cues.
    """
    started = time.monotonic()
    engine = engine or AsrEngine()
    if not engine.is_loaded and on_loading is not None:
        on_loading()
    model = engine.ensure_loaded()
    language_arg = None if not language or language == "auto" else language
    segments, info = model.transcribe(
        audio_path,
        language=language_arg,
        task="transcribe",
        beam_size=config.ASR_BEAM_SIZE,
        best_of=config.ASR_BEAM_SIZE,
        temperature=0.0,
        condition_on_previous_text=True,
        word_timestamps=True,
        hotwords=config.ASR_HOTWORDS,
        vad_filter=True,
        vad_parameters={
            "threshold": 0.5,
            "min_speech_duration_ms": 100,
            "max_speech_duration_s": 15.0,
            "min_silence_duration_ms": 300,
            "speech_pad_ms": 200,
        },
    )
    info_duration = _finite(getattr(info, "duration", None)) or duration_hint
    detected_language = getattr(info, "language", None)
    raw_segments: list[dict[str, Any]] = []
    raw_cues: list[dict[str, Any]] = []
    last_report = -1.0
    for index, segment in enumerate(segments):
        seg_start = _finite(getattr(segment, "start", None)) or 0.0
        seg_end = _finite(getattr(segment, "end", None)) or seg_start
        seg_text = str(getattr(segment, "text", "") or "").strip()
        words: list[dict[str, Any]] = []
        for word in getattr(segment, "words", None) or []:
            word_text = str(getattr(word, "word", "") or "")
            if not word_text:
                continue
            words.append(
                {
                    "start": _finite(getattr(word, "start", None)),
                    "end": _finite(getattr(word, "end", None)),
                    "text": word_text,
                    "probability": _finite(getattr(word, "probability", None)),
                }
            )
        raw = {
            "id": index,
            "start": round(seg_start, 3),
            "end": round(seg_end, 3),
            "text": seg_text,
            "avgLogprob": _finite(getattr(segment, "avg_logprob", None)),
            "noSpeechProb": _finite(getattr(segment, "no_speech_prob", None)),
            "compressionRatio": _finite(getattr(segment, "compression_ratio", None)),
            "temperature": _finite(getattr(segment, "temperature", None)),
            "words": words,
        }
        raw_segments.append(raw)
        raw_cues.extend(cues_from_segment(raw, detected_language or language))
        if on_progress is not None:
            total = info_duration or max(seg_end, 1.0)
            if seg_end >= last_report + 1.0 or seg_end >= total - 0.01:
                last_report = seg_end
                on_progress(min(seg_end, total), total)

    cues = finalize_cues(raw_cues, info_duration or None)
    if on_progress is not None:
        total = info_duration or max((seg["end"] for seg in raw_segments), default=0.0)
        on_progress(total, total)
    return TranscriptionResult(
        rawSegments=raw_segments,
        cues=cues,
        languageDetected=str(detected_language) if detected_language else None,
        languageProbability=_finite(getattr(info, "language_probability", None)),
        duration=float(info_duration or 0.0),
        model=config.model_display_name(),
        elapsedSeconds=round(time.monotonic() - started, 2),
        loadSeconds=engine.load_seconds,
        device=config.ASR_DEVICE,
        computeType=config.ASR_COMPUTE_TYPE,
    )


def low_confidence_segments(
    result: TranscriptionResult, threshold: float = -0.8, word_threshold: float = 0.2
) -> list[int]:
    """Segment ids that may contain ASR errors.

    Avg log-probability on a whole segment is a coarse signal. Token
    probabilities catch isolated uncertain words (often names or technical
    terms) even when the sentence-level score looks fine.
    """
    flagged: list[int] = []
    for segment in result.rawSegments:
        value = segment.get("avgLogprob")
        low_word = any(
            word.get("probability") is not None and float(word["probability"]) < word_threshold
            for word in (segment.get("words") or [])
        )
        if (value is not None and value < threshold) or low_word:
            flagged.append(int(segment["id"]))
    return flagged


def low_confidence_for_cue(
    cue: dict[str, Any], result: TranscriptionResult, threshold: float = -0.8, word_threshold: float = 0.2
) -> bool:
    """Whether a display cue overlaps a low-confidence raw ASR segment."""
    start = float(cue.get("start", 0.0))
    end = float(cue.get("end", start))
    for segment in result.rawSegments:
        seg_start = float(segment.get("start", 0.0))
        seg_end = float(segment.get("end", seg_start))
        if min(end, seg_end) - max(start, seg_start) <= 0.05:
            continue
        value = segment.get("avgLogprob")
        if value is not None and value < threshold:
            return True
        for word in segment.get("words") or []:
            prob = word.get("probability")
            if prob is None or float(prob) >= word_threshold:
                continue
            word_start = word.get("start")
            word_end = word.get("end")
            if word_start is None:
                return True
            word_start = float(word_start)
            word_end = float(word_end if word_end is not None else word_start)
            if min(end, word_end) - max(start, word_start) > -0.01:
                return True
    return False
