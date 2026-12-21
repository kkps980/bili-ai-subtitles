"""Command-line workflow: video URL -> traceable content pack directory."""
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
from videopack.danmaku import DanmakuResult, collect_bilibili_danmaku, write_danmaku_artifacts
from videopack.report import (
    iso_now,
    write_manifest,
    write_metadata,
    write_raw_and_subtitles,
    write_readme,
    write_screen_text_md,
    write_timeline_md,
    write_transcript_md,
)
from videopack.source import VideoPackError, download_audio, download_video, normalize_metadata, probe_video, validate_url
from videopack.transcribe import transcribe_full
from videopack.visuals import (
    Keyframe,
    VisualExtractionError,
    build_screen_segments,
    extract_keyframes,
    format_clock,
    make_contact_sheet,
    run_ocr,
)

LOW_THRESHOLD = -0.8


class ConsoleProgress:
    """Throttled single-line-ish progress printer for long CPU stages."""

    def __init__(self, label: str, step: int = 10) -> None:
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


def _fmt_duration(seconds: float) -> str:
    seconds = float(seconds or 0)
    if seconds >= 3600:
        return f"{int(seconds // 3600)}:{int(seconds % 3600) // 60:02d}:{int(seconds % 60):02d}"
    return f"{int(seconds // 60):02d}:{int(seconds % 60):02d}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="extract_video.py",
        description="把一个视频链接提取成尽量少丢信息的本地内容包：完整语音转写 + 关键帧 + 屏幕 OCR + 元数据（不做摘要）。",
    )
    parser.add_argument("url", nargs="?", help="视频链接（yt-dlp 支持的站点；B站普通视频/分P已实测）")
    parser.add_argument("--out", type=Path, default=None, help="输出目录；默认 outputs/<视频ID>/，已存在则自动加 _2、_3...")
    parser.add_argument("--language", choices=["zh", "auto", "en", "ja", "ko"], default="zh", help="语音识别语言（默认 zh）")
    parser.add_argument("--model", default=None, help="faster-whisper 模型目录或名称；默认使用项目中已配置的模型")
    parser.add_argument("--threads", type=int, default=None, help="CPU 线程数（默认沿用配置）")
    parser.add_argument("--no-visual", action="store_true", help="只做完整语音转写，不下载视频流/不抽帧/不OCR")
    parser.add_argument("--no-ocr", action="store_true", help="仍保存关键帧，但跳过 OCR")
    parser.add_argument("--no-danmaku", action="store_true", help="不获取B站弹幕（默认保存接口返回的全部弹幕原文与原始 protobuf）")
    parser.add_argument("--video-height", type=int, default=720, help="抽样用的视频流分辨率上限（默认 720p；文字小可试 1080）")
    parser.add_argument("--max-frames", type=int, default=60, help="最多保留多少张关键帧（默认 60）")
    parser.add_argument("--sample-interval", type=float, default=1.0, help="画面检测采样间隔秒（默认 1.0）")
    parser.add_argument("--max-gap", type=float, default=16.0, help="画面无变化时至少多久保存一帧（默认 16 秒）")
    parser.add_argument("--scene-threshold", type=float, default=0.015, help="画面变化阈值（默认 0.015，越小越敏感、帧越多）")
    parser.add_argument("--keep-media", dest="keep_media", action="store_true", default=True, help="在输出包的 media/ 中保留下载的音轨与视频流（默认行为）")
    parser.add_argument("--no-media", dest="keep_media", action="store_false", help="不保留原始音视频流，只保留文本、弹幕、OCR 与关键帧截图（省空间）")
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
    print(f"视频内容提取器 v{__version__}  |  不生成摘要，只做可追溯的原始内容归档")
    print("=" * 64)
    print("1/5 读取视频信息与弹幕…", flush=True)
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
        audio_path: Path | None = None
        video_path: Path | None = None
        frames: list[Keyframe] = []
        screens: list[dict[str, Any]] = []
        ocr_error: str | None = None
        contact_sheet: str | None = None
        media_files: list[str] = []
        visual_enabled = not args.no_visual
        danmaku_result = DanmakuResult(skipped=True)
        try:
            print("  获取B站弹幕（不筛选，保留原始 protobuf）…", flush=True)
            danmaku_result = collect_bilibili_danmaku(url, metadata, out, skip=args.no_danmaku)
            if danmaku_result.skipped:
                print("  已跳过弹幕（--no-danmaku）", flush=True)
            elif danmaku_result.available:
                stat_text = str(danmaku_result.statDanmaku) if danmaku_result.statDanmaku is not None else "未知"
                api_text = str(danmaku_result.apiReportedCount) if danmaku_result.apiReportedCount is not None else "未知"
                print(
                    f"  弹幕 {len(danmaku_result.entries)} 条（去重后；分段 {danmaku_result.fetchedSegments}/{danmaku_result.expectedSegments}）；"
                    f"当前分P接口声明 {api_text}；整条稿件统计 {stat_text}；原始 protobuf {danmaku_result.rawBytesTotal} 字节",
                    flush=True,
                )
                if (
                    danmaku_result.apiReportedCount is not None
                    and len(danmaku_result.entries) < danmaku_result.apiReportedCount
                ):
                    print(
                        "  [提示] 已保存的弹幕数少于当前分P接口声明数（常见于未登录请求的弹幕池上限、历史池或已删除弹幕）；"
                        "已保存接口返回的全部条目，差额写进 manifest.json 的 apiCountShortfall。",
                        flush=True,
                    )
                for warning in danmaku_result.warnings:
                    print(f"  [弹幕提示] {warning}", flush=True)
            else:
                print(f"  [提示] 未取得弹幕：{danmaku_result.error}", flush=True)

            print("2/5 下载音轨…", flush=True)
            audio_path = download_audio(url, work, on_progress=ConsoleProgress("下载音轨", step=20))

            print("3/5 本地语音识别（faster-whisper，CPU）…", flush=True)
            load_started = time.monotonic()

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

            if visual_enabled:
                print(f"4/5 下载用于抽样的视频流（≤{args.video_height}p）…", flush=True)
                video_path = download_video(
                    url,
                    work,
                    max_height=args.video_height,
                    on_progress=ConsoleProgress("下载视频", step=20),
                )
                print("5/5 抽取代表关键帧…", flush=True)
                last_frame_print = {"t": 0.0}

                def on_frame_progress(t: float, total: float, saved: int) -> None:
                    if t >= last_frame_print["t"] + 8.0 or t >= total - 0.01:
                        last_frame_print["t"] = t
                        print(f"  扫描画面 {format_clock(t)} / {format_clock(total)}，已保留 {saved} 帧", flush=True)

                frames = extract_keyframes(
                    video_path,
                    out / "frames",
                    duration_hint=float(metadata.get("duration") or result.duration or 0),
                    max_frames=args.max_frames,
                    sample_interval=args.sample_interval,
                    max_gap=args.max_gap,
                    change_threshold=args.scene_threshold,
                    on_progress=on_frame_progress,
                )
                contact_sheet = make_contact_sheet(frames, out)
                print(f"  保留 {len(frames)} 张关键帧，总览图: {contact_sheet or '未生成'}", flush=True)
                if args.no_ocr:
                    print("  已按 --no-ocr 跳过 OCR，只保留关键帧。", flush=True)
                else:
                    print("  本地 OCR 识别屏幕文字（RapidOCR）…", flush=True)

                    def on_ocr(pos: int, total: int, lines: int) -> None:
                        if pos == total or pos == 1 or pos % 3 == 0:
                            print(f"  OCR {pos}/{total} 帧（本帧 {lines} 行）", flush=True)

                    ocr_error = run_ocr(frames, out, on_progress=on_ocr)
                    if ocr_error:
                        print(f"  [警告] {ocr_error}", flush=True)
                    screens = build_screen_segments(frames, float(metadata.get("duration") or result.duration or 0))
                    print(f"  得到 {len(screens)} 个有文字的独立屏幕段", flush=True)
            else:
                print("4/5 已跳过视频流下载与画面提取（--no-visual）", flush=True)

            if args.keep_media:
                media_dir = out / "media"
                media_dir.mkdir(parents=True, exist_ok=True)
                if audio_path is not None:
                    target = media_dir / ("audio" + audio_path.suffix.lower())
                    shutil.copy2(audio_path, target)
                    media_files.append(target.relative_to(out).as_posix())
                if video_path is not None:
                    target = media_dir / ("video" + video_path.suffix.lower())
                    shutil.copy2(video_path, target)
                    media_files.append(target.relative_to(out).as_posix())

            print("写入内容包…", flush=True)
            generated_at = iso_now()
            settings = {
                "languageRequested": args.language,
                "model": result.model,
                "threads": config.ASR_THREADS,
                "visualEnabled": visual_enabled,
                "ocrEnabled": bool(visual_enabled and not args.no_ocr),
                "videoHeightLimit": args.video_height if visual_enabled else None,
                "maxFrames": args.max_frames if visual_enabled else None,
                "sampleIntervalSeconds": args.sample_interval if visual_enabled else None,
                "maxGapSeconds": args.max_gap if visual_enabled else None,
                "sceneThreshold": args.scene_threshold if visual_enabled else None,
                "keepMedia": bool(args.keep_media),
                "danmakuEnabled": bool(not args.no_danmaku),
            }
            write_metadata(out, metadata, generated_at)
            write_transcript_md(out, {**metadata, "requestedLanguage": args.language}, result, LOW_THRESHOLD)
            write_screen_text_md(out, metadata, frames, screens, ocr_error)
            write_timeline_md(out, metadata, result, screens, LOW_THRESHOLD)
            write_raw_and_subtitles(out, metadata, result, frames, screens, LOW_THRESHOLD)
            write_danmaku_artifacts(out, metadata, danmaku_result)
            write_readme(
                out,
                metadata,
                result,
                frames,
                screens,
                generated_at=generated_at,
                settings=settings,
                ocr_error=ocr_error,
                visual_enabled=visual_enabled,
                contact_sheet=contact_sheet,
                media_files=media_files,
                danmaku=danmaku_result,
            )
            manifest = write_manifest(
                out,
                metadata,
                result,
                frames,
                screens,
                generated_at=generated_at,
                settings=settings,
                ocr_error=ocr_error,
                visual_enabled=visual_enabled,
                contact_sheet=contact_sheet,
                media_files=media_files,
                elapsed_seconds=time.monotonic() - started,
                danmaku=danmaku_result,
            )
            print("=" * 64)
            print("提取完成（未生成摘要）")
            print(f"输出目录: {out}")
            print(f"  语音: {manifest['transcript']['cueCount']} 条短字幕，覆盖到 {format_clock(manifest['transcript']['coveredEnd'])} / {format_clock(metadata.get('duration') or result.duration)}")
            print(f"  画面: {len(frames)} 张关键帧，{len(screens)} 个 OCR 屏幕段")
            print(f"  弹幕: {len(danmaku_result.entries)} 条（接口返回的全部原文，未筛选）")
            print("建议先打开: timeline.md（时间线）或 README.md（说明与覆盖范围）")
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
            # Temporary downloads never remain in output unless --keep-media copied them.
            try:
                shutil.rmtree(work, ignore_errors=True)
            except Exception:
                pass
    except VideoPackError as exc:
        print(f"\n提取失败：{exc}", file=sys.stderr)
        return 1
    except VisualExtractionError as exc:
        print(f"\n画面提取失败：{exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n已取消。", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"\n提取失败（未预期错误）：{exc}", file=sys.stderr)
        if os.environ.get("VIDEOPACK_DEBUG") == "1":
            traceback.print_exc()
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
