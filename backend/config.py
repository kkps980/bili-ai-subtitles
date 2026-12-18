"""Runtime configuration for the local Bilibili subtitle backend."""
from __future__ import annotations

import os
from pathlib import Path

# huggingface.co can be slow or unreachable from mainland China. The mirror is
# only used for downloads; the bundled setup script also writes the model to a
# local directory so normal transcription needs no network access.
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BACKEND_DIR.parent

DATA_DIR = Path(os.environ.get("BILI_AI_DATA_DIR", str(BACKEND_DIR / "data"))).resolve()
CACHE_DIR = DATA_DIR / "cache"
WORK_DIR = DATA_DIR / "work"
LOG_DIR = DATA_DIR / "logs"
MODEL_DIR = DATA_DIR / "models"
BUNDLED_MODEL_DIR = MODEL_DIR / "faster-whisper-small"

for _directory in (DATA_DIR, CACHE_DIR, WORK_DIR, LOG_DIR, MODEL_DIR):
    _directory.mkdir(parents=True, exist_ok=True)

VERSION = "0.1.0"
HOST = os.environ.get("BILI_ASR_HOST", "127.0.0.1")
PORT = int(os.environ.get("BILI_ASR_PORT", "8765"))
DEFAULT_LANGUAGE = os.environ.get("BILI_ASR_LANGUAGE", "auto")
ALLOWED_LANGUAGES = ("auto", "zh", "en", "ja", "ko")
MAX_AUDIO_SECONDS = int(os.environ.get("BILI_AI_MAX_SECONDS", "14400"))  # 4 hours

# A few CPU threads are intentionally left free for the browser and Bilibili.
_default_threads = max(4, min(14, (os.cpu_count() or 8) - 2))
ASR_THREADS = int(os.environ.get("BILI_ASR_THREADS", str(_default_threads)))
ASR_DEVICE = os.environ.get("BILI_ASR_DEVICE", "cpu")
ASR_COMPUTE_TYPE = os.environ.get("BILI_ASR_COMPUTE_TYPE", "int8")
ASR_BEAM_SIZE = int(os.environ.get("BILI_ASR_BEAM_SIZE", "5"))
ASR_HOTWORDS = os.environ.get("BILI_ASR_HOTWORDS", "").strip() or None


def resolve_model() -> str:
    """Return the local model directory (or a faster-whisper alias if custom)."""
    explicit = os.environ.get("BILI_ASR_MODEL")
    if explicit:
        return explicit
    if (BUNDLED_MODEL_DIR / "model.bin").exists():
        return str(BUNDLED_MODEL_DIR)
    # faster-whisper will try the configured HF endpoint for the named model.
    return "small"


def model_display_name() -> str:
    explicit = os.environ.get("BILI_ASR_MODEL")
    if explicit:
        return Path(explicit).name if Path(explicit).exists() else explicit
    return "faster-whisper-small"
