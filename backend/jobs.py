"""In-process job queue for downloading audio and streaming subtitle cues."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import config
from asr import AsrEngine, TranscribeCancelled
from bilibili import BilibiliUrlError, DownloadCancelled, VideoRef, canonicalize_url, download_audio
from captioner import finalize_cues, format_clock

logger = logging.getLogger("bili_asr.jobs")

TERMINAL_STATES = {"done", "error", "cancelled"}
CACHE_SCHEMA = 1


@dataclass
class Job:
    id: str
    url: str
    video_key: str
    language: str
    model: str
    state: str = "queued"
    stage: str = "queued"
    progress: float = 0.0
    message: str = "排队中…"
    title: str = ""
    duration: float = 0.0
    transcribed_until: float = 0.0
    cues: list[dict[str, Any]] = field(default_factory=list)
    error: dict[str, str] | None = None
    cached: bool = False
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    first_cue_at: float | None = None
    cancel_event: threading.Event = field(default_factory=threading.Event, repr=False)


class JobManager:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._jobs: dict[str, Job] = {}
        self._active_by_cache: dict[str, str] = {}
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="bili-asr-job")
        self.engine = AsrEngine()
        self._prewarm_error: str | None = None
        self._prewarm_thread: threading.Thread | None = None

    # ------------------------------------------------------------------ models
    def prewarm(self) -> None:
        if os.environ.get("BILI_ASR_PRELOAD", "1") == "0" or self.engine.is_loaded:
            return
        if self._prewarm_thread is not None and self._prewarm_thread.is_alive():
            return

        def run() -> None:
            try:
                self.engine.ensure_loaded()
            except Exception as exc:  # surfaced in /api/health and on the next job
                self._prewarm_error = str(exc)
                logger.exception("Model preload failed")

        self._prewarm_thread = threading.Thread(target=run, name="bili-asr-prewarm", daemon=True)
        self._prewarm_thread.start()

    # ----------------------------------------------------------------- helpers
    @staticmethod
    def _cache_key(video_key: str, language: str, model: str) -> str:
        raw = f"{video_key}|{language}|{model}".encode("utf-8")
        return hashlib.sha256(raw).hexdigest()[:28]

    @staticmethod
    def _cache_path(video_key: str, language: str, model: str) -> Path:
        return config.CACHE_DIR / f"v1_{JobManager._cache_key(video_key, language, model)}.json"

    def _read_cache(self, path: Path, ref: VideoRef, language: str, model: str) -> dict[str, Any] | None:
        try:
            if not path.exists():
                return None
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("schema") != CACHE_SCHEMA or data.get("videoKey") != ref.key:
                return None
            if data.get("language") != language or data.get("model") != model:
                return None
            cues = data.get("cues")
            if not isinstance(cues, list):
                return None
            for cue in cues:
                if (
                    not isinstance(cue, dict)
                    or not isinstance(cue.get("text"), str)
                    or not isinstance(cue.get("start"), (int, float))
                    or not isinstance(cue.get("end"), (int, float))
                ):
                    return None
            return data
        except Exception:
            logger.warning("Ignoring unreadable subtitle cache %s", path, exc_info=True)
            return None

    def _write_cache(self, path: Path, job: Job) -> None:
        data = {
            "schema": CACHE_SCHEMA,
            "videoKey": job.video_key,
            "url": job.url,
            "title": job.title,
            "duration": job.duration,
            "language": job.language,
            "model": job.model,
            "cues": job.cues,
            "createdAt": time.time(),
            "version": config.VERSION,
        }
        tmp = path.with_name(path.name + f".{job.id}.tmp")
        try:
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass

    def _snapshot_unlocked(self, job: Job) -> dict[str, Any]:
        return {
            "id": job.id,
            "state": job.state,
            "stage": job.stage,
            "progress": round(max(0.0, min(100.0, job.progress * 100.0)), 1),
            "message": job.message,
            "title": job.title,
            "videoKey": job.video_key,
            "url": job.url,
            "language": job.language,
            "model": job.model,
            "duration": round(job.duration, 3),
            "transcribedUntil": round(job.transcribed_until, 3),
            "cues": [dict(cue) for cue in job.cues],
            "error": job.error,
            "cached": job.cached,
            "createdAt": job.created_at,
            "updatedAt": job.updated_at,
            "finishedAt": job.finished_at,
            "elapsed": round((job.finished_at or time.time()) - job.created_at, 2),
        }

    def snapshot(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return None if job is None else self._snapshot_unlocked(job)

    def _update(self, job: Job, **changes: Any) -> None:
        with self._lock:
            if job.state in TERMINAL_STATES:
                return
            for key, value in changes.items():
                setattr(job, key, value)
            job.updated_at = time.time()

    # -------------------------------------------------------------- public API
    def health(self) -> dict[str, Any]:
        with self._lock:
            busy = any(job.state in ("queued", "running") for job in self._jobs.values())
            queued = sum(1 for job in self._jobs.values() if job.state == "queued")
        return {
            "ok": True,
            "version": config.VERSION,
            "model": config.model_display_name(),
            "modelLoaded": self.engine.is_loaded,
            "modelLoadSeconds": self.engine.load_seconds,
            "prewarmError": self._prewarm_error,
            "busy": busy,
            "queued": queued,
            "threads": config.ASR_THREADS,
        }

    def create_job(self, url: str, language: str | None = None, *, force: bool = False) -> dict[str, Any]:
        ref = canonicalize_url(url)
        lang = (language or config.DEFAULT_LANGUAGE or "auto").strip().lower()
        if lang not in config.ALLOWED_LANGUAGES:
            raise ValueError(f"不支持的识别语言：{lang}")
        model = config.model_display_name()
        cache_path = self._cache_path(ref.key, lang, model)
        cache_key = self._cache_key(ref.key, lang, model)

        with self._lock:
            # Reuse a running job for the same video/language/model. The
            # extension can call this repeatedly after SPA navigation without
            # creating duplicate inference work.
            active_id = self._active_by_cache.get(cache_key)
            if active_id:
                active = self._jobs.get(active_id)
                if active is not None and active.state in ("queued", "running"):
                    return self._snapshot_unlocked(active)
                self._active_by_cache.pop(cache_key, None)

            if not force:
                cached = self._read_cache(cache_path, ref, lang, model)
                if cached is not None:
                    job = Job(
                        id=cache_key[:12],
                        url=ref.canonical_url,
                        video_key=ref.key,
                        language=lang,
                        model=model,
                        state="done",
                        stage="done",
                        progress=1.0,
                        message="字幕已从本地缓存加载",
                        title=str(cached.get("title") or ref.video_id),
                        duration=float(cached.get("duration") or 0.0),
                        transcribed_until=float(cached.get("duration") or 0.0),
                        cues=[dict(cue) for cue in cached["cues"]],
                        cached=True,
                        finished_at=time.time(),
                    )
                    self._jobs[job.id] = job
                    return self._snapshot_unlocked(job)

            job = Job(
                id=uuid.uuid4().hex[:12],
                url=ref.canonical_url,
                video_key=ref.key,
                language=lang,
                model=model,
            )
            self._jobs[job.id] = job
            self._active_by_cache[cache_key] = job.id
            self._executor.submit(self._run_job, job, ref, cache_key)

        return self.snapshot(job.id)  # type: ignore[return-value]

    def cancel(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            if job.state in ("queued", "running"):
                job.cancel_event.set()
                job.message = "正在取消…"
                job.updated_at = time.time()
            return self._snapshot_unlocked(job)

    # ------------------------------------------------------------------ worker
    def _finish_cancelled(self, job: Job) -> None:
        with self._lock:
            if job.state in TERMINAL_STATES:
                return
            job.state = "cancelled"
            job.stage = "cancelled"
            job.message = "已取消"
            job.error = None
            job.finished_at = job.updated_at = time.time()
        logger.info("Job %s cancelled", job.id)

    def _run_job(self, job: Job, ref: VideoRef, cache_key: str) -> None:
        started = time.monotonic()
        work_dir = config.WORK_DIR / job.id
        succeeded = False
        try:
            if job.cancel_event.is_set():
                self._finish_cancelled(job)
                return
            self._update(
                job,
                state="running",
                stage="downloading",
                progress=0.01,
                message="正在解析视频并获取音轨…",
            )

            def on_info(info: dict[str, Any]) -> None:
                duration = float(info.get("duration") or 0.0)
                with self._lock:
                    if job.state in TERMINAL_STATES:
                        return
                    job.title = str(info.get("title") or job.title or ref.video_id)
                    job.duration = duration
                    job.updated_at = time.time()
                if duration > config.MAX_AUDIO_SECONDS:
                    raise RuntimeError(
                        f"视频时长 {format_clock(duration)} 超过上限 {format_clock(config.MAX_AUDIO_SECONDS)}"
                    )

            def on_progress(fraction: float) -> None:
                self._update(
                    job,
                    progress=0.01 + 0.06 * fraction,
                    message=f"下载音轨中 {int(min(1.0, fraction) * 100)}%",
                )

            audio_path, summary = download_audio(
                ref,
                work_dir,
                on_progress=on_progress,
                on_info=on_info,
                cancel_event=job.cancel_event,
            )
            if job.cancel_event.is_set():
                raise DownloadCancelled("任务已取消")
            with self._lock:
                job.title = str(summary.get("title") or job.title or ref.video_id)
                if summary.get("duration"):
                    job.duration = float(summary["duration"])
                job.updated_at = time.time()

            # Model loading belongs to the job's progress. With preload this is
            # normally already warm; the first ever run may take a little longer.
            self._update(
                job,
                stage="loading",
                progress=max(job.progress, 0.075),
                message="正在准备语音模型…",
            )
            if not self.engine.is_loaded:
                self.engine.ensure_loaded(
                    lambda: self._update(job, message="正在加载语音模型（首次较慢）…")
                )
            self._update(
                job,
                stage="transcribing",
                progress=max(job.progress, 0.10),
                message="正在识别语音…",
            )

            for new_cues, segment_end, info in self.engine.transcribe(
                str(audio_path), job.language, cancel_event=job.cancel_event
            ):
                now = time.time()
                with self._lock:
                    if job.state in TERMINAL_STATES:
                        return
                    if new_cues:
                        job.cues.extend(new_cues)
                        if job.first_cue_at is None:
                            job.first_cue_at = now
                        job.transcribed_until = max(job.transcribed_until, float(segment_end))
                    duration = job.duration or float(getattr(info, "duration", 0.0) or 0.0)
                    if not job.duration and duration:
                        job.duration = duration
                    ratio = min(1.0, job.transcribed_until / duration) if duration > 0 else 0.0
                    job.progress = max(job.progress, 0.10 + 0.88 * ratio)
                    job.updated_at = now
                    if new_cues:
                        job.message = f"正在识别 {format_clock(job.transcribed_until)} / {format_clock(duration)}"

            if job.cancel_event.is_set():
                raise TranscribeCancelled()

            self._update(job, stage="finalizing", progress=max(job.progress, 0.99), message="正在整理字幕…")
            final = finalize_cues(job.cues, job.duration or None)
            # Preserve original segment times when finalization produced no cues.
            if not final and job.cues:
                final = job.cues
            with self._lock:
                if job.state in TERMINAL_STATES:
                    return
                job.cues = final
                job.transcribed_until = job.duration or max((c["end"] for c in final), default=0.0)
                job.state = "done"
                job.stage = "done"
                job.progress = 1.0
                job.message = f"字幕已就绪，共 {len(final)} 条" if final else "没有识别到语音"
                job.error = None
                job.finished_at = job.updated_at = time.time()
                job.elapsed_seconds = round(time.monotonic() - started, 2)
            succeeded = bool(final)
            if final:
                try:
                    self._write_cache(self._cache_path(ref.key, job.language, job.model), job)
                except Exception:
                    logger.exception("Could not write subtitle cache for job %s", job.id)
            logger.info(
                "Job %s done: duration=%.1fs cues=%d elapsed=%.1fs first_cue=%s",
                job.id,
                job.duration,
                len(final),
                time.monotonic() - started,
                None if job.first_cue_at is None else round(job.first_cue_at - job.created_at, 2),
            )
        except (DownloadCancelled, TranscribeCancelled):
            self._finish_cancelled(job)
        except Exception as exc:
            if job.cancel_event.is_set():
                self._finish_cancelled(job)
            else:
                logger.error("Job %s failed: %s", job.id, exc)
                logger.debug("%s", traceback.format_exc())
                code = "transcription_failed"
                message = "生成字幕失败"
                hint = ""
                if isinstance(exc, BilibiliUrlError):
                    code = "invalid_url"
                    message = str(exc)
                elif isinstance(exc, RuntimeError) and str(exc).startswith("获取B站音轨失败"):
                    code = "download_failed"
                    message = "无法获取这个B站的音轨"
                    hint = "请确认视频能正常播放，且不是直播、付费课程或受版权/地区限制的内容。详细信息：" + str(exc)[:280]
                elif isinstance(exc, RuntimeError) and ("语音模型" in str(exc) or "识别" in str(exc)):
                    code = "model_failed"
                    message = "语音模型加载或识别失败"
                    hint = str(exc)[:500]
                elif isinstance(exc, RuntimeError):
                    code = "processing_failed"
                    message = "处理视频失败"
                    hint = str(exc)[:400]
                else:
                    hint = str(exc)[:300]
                with self._lock:
                    job.state = "error"
                    job.stage = "error"
                    job.error = {"code": code, "message": message, "hint": hint}
                    job.message = message
                    job.finished_at = job.updated_at = time.time()
        finally:
            with self._lock:
                active_id = self._active_by_cache.get(cache_key)
                if active_id == job.id:
                    self._active_by_cache.pop(cache_key, None)
                if job.state in TERMINAL_STATES and job.finished_at is None:
                    job.finished_at = time.time()
            # Keep failed work files out of the user's data directory. Only
            # remove the exact per-job directory created under WORK_DIR.
            try:
                resolved = work_dir.resolve()
                if resolved.parent == config.WORK_DIR.resolve() and resolved.exists():
                    shutil.rmtree(resolved, ignore_errors=True)
            except OSError:
                logger.warning("Could not clean work directory %s", work_dir, exc_info=True)

    def shutdown(self) -> None:
        with self._lock:
            for job in self._jobs.values():
                if job.state in ("queued", "running"):
                    job.cancel_event.set()
            self._executor.shutdown(wait=False, cancel_futures=True)
