"""Entry point for the video content extractor.

Usage: python extract_video.py "https://www.bilibili.com/video/BV.../?p=1"
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from videopack.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
