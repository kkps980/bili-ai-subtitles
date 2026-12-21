"""Command-line workflow: video URL -> spoken transcript text.

Only text is saved. The audio track is downloaded into a temporary work folder
for local speech recognition and deleted afterwards; no audio, video, images,
OCR or danmaku are written into the output directory.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path
from typing import Any

import config
from videopack import __version__
from videopack.report import format_clock, iso_now, write_text_pack
from videopack.source import VideoPackError, download_audio, normalize_metadata, probe_video, validate_url
from videopack.transcribe import transcribe_full


class ConsoleProgress:
    """Throttled progress printer for the audio download."""

    def __init__(self, label: str, step: int = 20) -> None:
        self.label = label
        self.step = step
        self.last_bucket = -1

    def __call__(self, fraction: float) -> None:
        pct = max(0, min(100, int(round(float(fraction) * 100))))
        bucket = pct // self.step
        if bucket != self.last_bucket or pct >= 100:
            self.last_bucket = bucket
            print(f"  {self.label} {pct}%", flush=True)


def _safe_id(metadata: dict[str, Any]) -> str:
    raw = str(metadata.get("id") or "video")
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip("._-")
    return (safe or "video")[:90]


def _prepare_output_dir(requested: Path | None, metadata: dict[str, Any]) -> Path:
    if requested is not None:
        out = requested.expanduser().resolve()
        if out.exists() and any(out.iterdir()):
            raise VideoPackError(f"输出目录已存在且不为空：{out}\n请指定一个新的 --out 目录。")
        out.mkdir(parents=True, exist_ok=True)
        return out
    base = config.PROJECT_DIR / "outputs" / _safe_id(metadata)
    if not base.exists() or not any(base.iterdir()):
        base.mkdir(parents=True, exist_ok=True)
        return base
    for i in range(2, 1000):
        candidate = base.with_name(f"{base.name}_{i}")
        if not candidate.exists() or not any(candidate.iterdir()):
            candidate.mkdir(parents=True, exist_ok=True)
            return candidate
    raise VideoPackError(f"无法为输出创建唯一目录（{base} 已存在多个副本）")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="extract_video.py",
        description="把视频链接转为可读、可复制的文字稿（只保存文字；不保存音频、视频、图片或弹幕）。",
    )
    parser.add_argument("url", nargs="?", help="视频链接（yt-dlp 支持的站点；B站普通视频/分P已实测）")
    parser.add_argument("--out", type=Path, default=None, help="输出目录；默认 outputs/<视频ID>/，已存在则自动加 _2、_3...")
    parser.add_argument("--language", choices=["zh", "auto", "en", "ja", "ko"], default="zh", help="语音识别语言（默认 zh）")
    parser.add_argument("--model", default=None, help="faster-whisper 模型目录或名称；默认使用项目中已配置的模型")
    parser.add_argument("--threads", type=int, default=None, help="CPU 线程数（默认沿用配置）")
    parser.add_argument("--open", dest="open_after", action="store_true", help="完成后打开输出文件夹")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    url = args.url
    if not url:
        if not sys.stdin.isatty():
            parser.error("缺少视频链接")
        url = input("请输入视频链接: ").strip()
    if not url:
        parser.error("缺少视频链接")

    started = time.monotonic()
    print("=" * 64)
    print(f"视频转文字 v{__version__}  |  只输出文字稿，不保存音视频、图片或弹幕")
    print("=" * 64)
    print("1/4 读取视频信息…", flush=True)
    try:
        url = validate_url(url)
        info = probe_video(url)
        metadata = normalize_metadata(info, url)
        metadata["requestedLanguage"] = args.language
        print(f"  标题: {metadata.get('title')}")
        print(f"  作者: {metadata.get('uploader') or '未知'}")
        print(f"  时长: {format_clock(metadata.get('duration') or 0)}  |  平台: {metadata.get('extractor') or '未知'}")
        out = _prepare_output_dir(args.out, metadata)
        print(f"  输出目录: {out}")

        if args.model:
            os.environ["BILI_ASR_MODEL"] = args.model
        if args.threads:
            config.ASR_THREADS = max(1, int(args.threads))

        work = Path(tempfile.mkdtemp(prefix="videopack_", dir=str(config.WORK_DIR)))
        try:
            print("2/4 下载临时音轨（只用于识别，完成后自动删除）…", flush=True)
            audio_path = download_audio(url, work, on_progress=ConsoleProgress("下载音轨"), info=info)

            print("3/4 本地语音识别（faster-whisper，CPU）…", flush=True)

            def on_loading() -> None:
                print("  正在加载语音模型（首次较慢）…", flush=True)

            last_print = {"t": -1.0}

            def on_transcribe(processed: float, total: float) -> None:
                if processed >= last_print["t"] + 5.0 or abs(processed - total) < 0.01:
                    last_print["t"] = processed
                    print(f"  识别进度 {format_clock(processed)} / {format_clock(total)}", flush=True)

            from asr import AsrEngine

            engine = AsrEngine()
            result = transcribe_full(
                str(audio_path),
                args.language,
                duration_hint=float(metadata.get("duration") or 0.0),
                on_progress=on_transcribe,
                on_loading=on_loading,
                engine=engine,
            )
            print(
                f"  语音转写完成: {len(result.rawSegments)} 个语音段 → {len(result.cues)} 条短字幕；"
                f"语言 {result.languageDetected or '未知'}；耗时 {result.elapsedSeconds:.1f}s",
                flush=True,
            )

            print("4/4 写入文字稿…", flush=True)
            generated_at = iso_now()
            settings = {
                "mode": "text-only",
                "languageRequested": args.language,
                "model": result.model,
                "threads": config.ASR_THREADS,
                "loadSeconds": result.loadSeconds,
            }
            manifest = write_text_pack(
                out,
                metadata,
                result,
                generated_at=generated_at,
                settings=settings,
                elapsed_seconds=time.monotonic() - started,
            )
            print("=" * 64)
            print("转写完成（只保存文字稿）")
            print(f"输出目录: {out}")
            print(
                f"  {manifest['transcript']['cueCount']} 条字幕，"
                f"{manifest['transcript']['characterCount']} 个字符，"
                f"低置信 {manifest['transcript']['lowConfidenceSegmentCount']} 段"
            )
            print("  文字稿: transcript.txt（纯文字，可直接复制）")
            print("  字幕文件: transcript.srt / transcript.vtt")
            print("=" * 64)
            if args.open_after:
                try:
                    if os.name == "nt":
                        os.startfile(str(out))  # type: ignore[attr-defined]
                    else:
                        print(f"请手动打开目录：{out}")
                except Exception as exc:
                    print(f"[警告] 无法自动打开目录: {exc}")
            return 0
        finally:
            # The temporary audio/download folder never belongs to the text pack.
            shutil.rmtree(work, ignore_errors=True)
    except VideoPackError as exc:
        print(f"\n转写失败：{exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n已取消。", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"\n转写失败（未预期错误）：{exc}", file=sys.stderr)
        if os.environ.get("VIDEOPACK_DEBUG") == "1":
            traceback.print_exc()
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
