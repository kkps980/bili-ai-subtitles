"""Local HTTP API for the Bilibili AI subtitle extension.

Run:  .venv\\Scripts\\python.exe server.py
The server listens on 127.0.0.1 only and never uploads audio.
"""
from __future__ import annotations

import logging
import logging.handlers
import re
import sys
from contextlib import asynccontextmanager
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

import config
from captioner import format_clock, to_srt, to_vtt
from jobs import JobManager

logger = logging.getLogger("bili_asr.server")


def configure_logging() -> None:
    root = logging.getLogger()
    if getattr(root, "_bili_asr_configured", False):
        return
    root.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%H:%M:%S")
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(formatter)
    root.addHandler(stream)
    try:
        file_handler = logging.handlers.RotatingFileHandler(
            config.LOG_DIR / "backend.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8"
        )
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)
    except Exception:
        # A read-only data directory should not prevent the API from running.
        pass
    root._bili_asr_configured = True  # type: ignore[attr-defined]


manager = JobManager()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    logger.info("Bili AI Subtitles backend %s starting; model=%s", config.VERSION, config.model_display_name())
    manager.prewarm()
    yield
    manager.shutdown()


app = FastAPI(title="Bili AI Subtitles", version=config.VERSION, lifespan=lifespan)

# Only the browser extension (and the local Swagger page) can call this API
# from a browser context. The old wildcard CORS policy would let any website
# visited while the backend is running start CPU-heavy jobs on localhost.
ALLOWED_ORIGIN_RE = r"^(?:chrome-extension|moz-extension)://[a-z0-9-]+$|^http://(?:127\.0\.0\.1|localhost):8765$"
ALLOWED_ORIGIN = re.compile(ALLOWED_ORIGIN_RE, re.IGNORECASE)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[],
    allow_origin_regex=ALLOWED_ORIGIN_RE,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
    max_age=600,
)


@app.middleware("http")
async def reject_untrusted_browser_origins(request: Request, call_next):
    """Block cross-site requests from ordinary web pages by their Origin header.

    Non-browser clients (curl, the test-suite, local scripts) do not send an
    Origin header and remain usable for debugging. This is not account auth;
    the service is still a personal loopback service and must stay bound to
    127.0.0.1.
    """

    origin = request.headers.get("origin")
    if origin and not ALLOWED_ORIGIN.fullmatch(origin):
        return JSONResponse(
            status_code=403,
            content={"detail": "只允许浏览器扩展或本机管理页访问本地字幕服务"},
        )
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    return response


class CreateJobRequest(BaseModel):
    url: str = Field(..., min_length=1, max_length=2048, description="A normal bilibili.com/video/BV... or av... URL")
    language: str | None = Field(default=None, description="auto | zh | en | ja | ko")
    force: bool = Field(default=False, description="Ignore cached subtitles and transcribe again")


@app.get("/api/health")
def health() -> dict[str, Any]:
    return manager.health()


@app.get("/api/version")
def version() -> dict[str, str]:
    return {"version": config.VERSION, "model": config.model_display_name()}


@app.get("/api/cache")
def cache_info() -> dict[str, Any]:
    return manager.cache_stats()


@app.post("/api/cache/clear")
def clear_cache() -> dict[str, Any]:
    result = manager.clear_cache()
    return {"ok": True, **result, **manager.cache_stats()}


@app.post("/api/jobs")
def create_job(payload: CreateJobRequest) -> dict[str, Any]:
    try:
        return manager.create_job(payload.url, payload.language, force=payload.force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error creating job")
        raise HTTPException(status_code=500, detail=f"创建字幕任务失败: {exc}") from exc


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    snapshot = manager.snapshot(job_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="找不到这个字幕任务（服务可能重启过）")
    return snapshot


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> dict[str, Any]:
    snapshot = manager.cancel(job_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="找不到这个字幕任务")
    return snapshot


@app.get("/api/jobs/{job_id}/subtitles.vtt", response_class=PlainTextResponse)
def get_vtt(job_id: str) -> PlainTextResponse:
    snapshot = manager.snapshot(job_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="找不到这个字幕任务")
    if snapshot["state"] != "done":
        raise HTTPException(status_code=409, detail="字幕仍在生成中")
    return PlainTextResponse(
        to_vtt(snapshot["cues"]),
        media_type="text/vtt; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="bilibili-{job_id}.vtt"'},
    )


@app.get("/api/jobs/{job_id}/subtitles.srt", response_class=PlainTextResponse)
def get_srt(job_id: str) -> PlainTextResponse:
    snapshot = manager.snapshot(job_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="找不到这个字幕任务")
    if snapshot["state"] != "done":
        raise HTTPException(status_code=409, detail="字幕仍在生成中")
    return PlainTextResponse(
        to_srt(snapshot["cues"]),
        media_type="application/x-subrip; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="bilibili-{job_id}.srt"'},
    )


@app.get("/")
def index() -> Any:
    return {
        "name": "Bili AI Subtitles local backend",
        "version": config.VERSION,
        "health": "/api/health",
        "model": config.model_display_name(),
        "docs": "/docs",
        "note": "仅监听本机回环地址；音频不会离开本机。仅允许浏览器扩展和本机管理页调用。",
    }


if __name__ == "__main__":
    configure_logging()
    logger.info("Listening on http://%s:%s (model=%s)", config.HOST, config.PORT, config.model_display_name())
    logger.info("Health: http://%s:%s/api/health", config.HOST, config.PORT)
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="info", access_log=False)
