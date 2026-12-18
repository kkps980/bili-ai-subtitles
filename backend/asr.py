"""Local speech recognition using faster-whisper (CTranslate2, CPU int8)."""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, Iterator

import config
from captioner import cues_from_segment

logger = logging.getLogger("bili_asr.asr")


class TranscribeCancelled(Exception):
    """Raised between decoded segments when the user cancels a job."""


class AsrEngine:
    """Lazily loads the model once and serves transcription requests."""

    def __init__(self) -> None:
        self._model: Any | None = None
        self._load_lock = threading.Lock()
        self.model_path: str | None = None
        self.load_seconds: float | None = None
        self.loaded_at: float | None = None

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def ensure_loaded(self, on_loading: Callable[[], None] | None = None) -> Any:
        if self._model is not None:
            return self._model
        with self._load_lock:
            if self._model is not None:
                return self._model
            if on_loading is not None:
                on_loading()
            from faster_whisper import WhisperModel

            path = config.resolve_model()
            started = time.monotonic()
            logger.info(
                "Loading Whisper model %s on %s (%s), threads=%s",
                path,
                config.ASR_DEVICE,
                config.ASR_COMPUTE_TYPE,
                config.ASR_THREADS,
            )
            try:
                model = WhisperModel(
                    path,
                    device=config.ASR_DEVICE,
                    compute_type=config.ASR_COMPUTE_TYPE,
                    cpu_threads=config.ASR_THREADS,
                    num_workers=1,
                )
            except Exception as exc:
                hint = ""
                if path == "small":
                    hint = "；更快的方法：运行 scripts/setup-model.ps1 从 hf-mirror 直接下载 small 模型"
                raise RuntimeError(f"加载语音模型失败: {exc}{hint}") from exc
            self._model = model
            self.model_path = path
            self.load_seconds = round(time.monotonic() - started, 2)
            self.loaded_at = time.time()
            logger.info("Model loaded in %.2fs", self.load_seconds)
            return model

    def transcribe(
        self,
        audio_path: str,
        language: str = "auto",
        *,
        cancel_event: Any | None = None,
    ) -> Iterator[tuple[list[dict[str, Any]], float, Any]]:
        """Yield (new_cues, segment_end_seconds, transcription_info) progressively.

        This is a generator: faster-whisper decodes windows one at a time and
        yields each segment as soon as it is ready. VAD splits speech into
        shorter chunks so the first words can arrive before a full 30s window.
        """
        model = self.ensure_loaded()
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
        for segment in segments:
            if cancel_event is not None and cancel_event.is_set():
                raise TranscribeCancelled()
            cues = cues_from_segment(segment, language or getattr(info, "language", None))
            end = max(
                float(getattr(segment, "end", 0.0) or 0.0),
                max((float(cue["end"]) for cue in cues), default=0.0),
            )
            yield cues, end, info
        # The final check catches a cancellation that came in after the last
        # segment was produced.
        if cancel_event is not None and cancel_event.is_set():
            raise TranscribeCancelled()
