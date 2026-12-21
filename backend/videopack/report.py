"""Write the human-readable and machine-readable artifacts of a content pack."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from captioner import to_srt, to_vtt
from videopack import PACK_SCHEMA, __version__
from videopack.transcribe import TranscriptionResult, low_confidence_for_cue, low_confidence_segments
from videopack.visuals import Keyframe, format_clock


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not text.endswith("\n"):
        text += "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def _fence(text: str, language: str = "text") -> str:
    text = text.rstrip("\n")
    longest = max((len(m.group(0)) for m in re.finditer(r"`+", text)), default=0)
    ticks = "`" * max(3, longest + 1)
    return f"{ticks}{language}\n{text}\n{ticks}"


def _md_link(url: str, label: str) -> str:
    if not url:
        return label
    return f"[{label}]({url})"


def _fmt_list(values: list[str]) -> str:
    return "、".join(values) if values else "（无）"


def _fmt_count(value: Any) -> str:
    if value is None:
        return "未知"
    return str(value)


def _cue_line(cue: dict[str, Any], result: TranscriptionResult, threshold: float) -> str:
    flag = " ⚠" if low_confidence_for_cue(cue, result, threshold) else ""
    return f"- **[{format_clock(cue['start'])}]** {str(cue.get('text', '')).strip()}{flag}"


def write_transcript_md(out_dir: Path, metadata: dict[str, Any], result: TranscriptionResult, threshold: float) -> None:
    low = low_confidence_segments(result, threshold)
    lines = [
        "# 语音全文转写",
        "",
        f"- 来源：{_md_link(metadata.get('webpageUrl') or metadata.get('originalUrl') or '', metadata.get('title') or '视频')}",
        f"- 识别语言：{result.languageDetected or '未知'}（请求：{metadata.get('requestedLanguage', 'auto')}）",
        f"- 模型：`{result.model}` · {result.device} {result.computeType}",
        f"- 原始语音段：{len(result.rawSegments)} 条；整理为短句：{len(result.cues)} 条",
        f"- 标识：⚠ 表示该句所在的原始语音段 `avg_logprob < {threshold}`，或其中某个词的概率低于 0.2；可能有错字、漏字或重复。",
        "",
        "> 这是**完整转写稿**，不是摘要；保留全部语音段，只按显示宽度拆成短句。ASR 仍可能出错，低置信段已用 ⚠ 标出。",
        "",
    ]
    if low:
        lines.append(f"> 低置信原始语音段共 {len(low)} 条。可在 `raw/transcript.json` 查看每一段的 avgLogprob、词级时间与逐词概率。")
        lines.append("")
    if result.cues:
        lines.extend(_cue_line(cue, result, threshold) for cue in result.cues)
    else:
        lines.append("（没有识别出语音内容）")
    _write_text(out_dir / "transcript.md", "\n".join(lines) + "\n")


def write_screen_text_md(
    out_dir: Path,
    metadata: dict[str, Any],
    frames: list[Keyframe],
    screens: list[dict[str, Any]],
    ocr_error: str | None,
) -> None:
    lines = [
        "# 屏幕文字（OCR）",
        "",
        f"- 来源：{_md_link(metadata.get('webpageUrl') or metadata.get('originalUrl') or '', metadata.get('title') or '视频')}",
        f"- 采样关键帧：{len(frames)} 张；有 OCR 文字的独立屏幕段：{len(screens)} 段",
        "- 文字来自本地 RapidOCR 对关键帧的识别，保留原始换行顺序；可能有 OCR 错字、漏字或把图标识别成字符。",
        "- **这是精简后的关键屏幕状态，不是逐帧视频**。动作、动画过程、语气和镜头意图不在 OCR 中。",
        "",
    ]
    if ocr_error:
        lines.extend([f"> OCR 未完成：{ocr_error}", ""])
    if frames:
        lines.extend(["关键帧总览：", "", "![关键帧总览](frames/contact_sheet.jpg)", ""] if (out_dir / "frames" / "contact_sheet.jpg").exists() else [])
    if not screens:
        lines.extend(["未识别出屏幕文字。仍可在 `frames/` 查看已保存的关键帧。", ""])
        _write_text(out_dir / "screen-text.md", "\n".join(lines) + "\n")
        return
    for screen in screens:
        lines.extend(
            [
                f"## 屏幕 {screen['index']} · {format_clock(screen['start'])} – {format_clock(screen['end'])}",
                "",
                f"![屏幕 {screen['index']}，{format_clock(screen['start'])}]({screen['image']})",
                "",
                _fence(screen.get("text") or ""),
                "",
            ]
        )
    _write_text(out_dir / "screen-text.md", "\n".join(lines) + "\n")


def write_timeline_md(
    out_dir: Path,
    metadata: dict[str, Any],
    result: TranscriptionResult,
    screens: list[dict[str, Any]],
    threshold: float,
) -> None:
    """Chronological read-through: on-screen text events and voice cues interleaved."""
    events: list[tuple[float, int, int, dict[str, Any]]] = []
    for i, screen in enumerate(screens):
        events.append((float(screen["start"]), 0, i, screen))
    for i, cue in enumerate(result.cues):
        events.append((float(cue.get("start", 0.0)), 1, i, cue))
    events.sort(key=lambda item: (item[0], item[1], item[2]))
    lines = [
        "# 同步时间线：语音 + 屏幕文字",
        "",
        f"来源：{_md_link(metadata.get('webpageUrl') or metadata.get('originalUrl') or '', metadata.get('title') or '视频')} · 时长 {format_clock(metadata.get('duration') or result.duration)}",
        "",
        "> 这是按时间顺序排好的**原始转写与屏幕 OCR 的并排档案**，不是摘要。语音由机器识别，屏幕文字由 OCR 识别；标 ⚠ 的语音段置信度较低。关键屏幕状态之间的动画过程未被逐帧记录。",
        "",
    ]
    has_screen_heading = False
    for _time, kind, _i, payload in events:
        if kind == 0:
            screen = payload
            has_screen_heading = True
            if lines and lines[-1].strip():
                lines.append("")
            lines.extend(
                [
                    f"<a id=\"screen-{screen['index']}\"></a>",
                    f"## {format_clock(screen['start'])} · 屏幕 {screen['index']}",
                    "",
                    f"![屏幕 {screen['index']}]({screen['image']})",
                    "",
                    _fence(screen.get("text") or ""),
                    "",
                    "**语音**",
                    "",
                ]
            )
        else:
            lines.append(_cue_line(payload, result, threshold))
    if not has_screen_heading:
        lines.append("（本次没有启用或没有提取到屏幕文字，以下只有语音。）")
        lines.append("")
    if not result.cues:
        lines.append("（没有识别出语音内容）")
    _write_text(out_dir / "timeline.md", "\n".join(lines) + "\n")


def write_readme(
    out_dir: Path,
    metadata: dict[str, Any],
    result: TranscriptionResult,
    frames: list[Keyframe],
    screens: list[dict[str, Any]],
    *,
    generated_at: str,
    settings: dict[str, Any],
    ocr_error: str | None,
    visual_enabled: bool,
    contact_sheet: str | None,
    media_files: list[str],
    danmaku: Any = None,
) -> None:
    title = metadata.get("title") or "未命名视频"
    duration = float(metadata.get("duration") or result.duration or 0)
    low = low_confidence_segments(result)
    description = (metadata.get("description") or "").strip()
    tags = metadata.get("tags") or []
    lines = [
        f"# {title}",
        "",
        f"> 视频内容提取包 · 生成于 {generated_at} · 工具版本 {__version__}",
        f"> 来源：{_md_link(metadata.get('webpageUrl') or metadata.get('originalUrl') or '', metadata.get('originalUrl') or metadata.get('webpageUrl') or '链接')}",
        "",
        "## 这个包是什么（以及不是什么）",
        "",
        "这是一个**尽量少丢信息的原始内容档案**：保留完整语音转写、词级时间、关键屏幕画面与 OCR 文字、B站接口返回的全部弹幕原文及原始 protobuf、来源元数据。它不是视频摘要，没有把内容压缩成几条结论；摘要、观点与二次创作应在这份档案之上另行生成，并明确标注为衍生内容。",
        "",
        "即便是不做摘要的提取，也仍有损失：语音是 ASR 识别稿（可能有错字、漏字、标点与同音误识），屏幕是抽样关键帧的 OCR（不是逐帧视频），语气、音乐、表情、动作过程与现场感无法完整保留。请把它当作可检索、可核对的时间索引，而不是看过视频的替代品。",
        "",
    ]
    if contact_sheet:
        lines.extend(["关键帧总览：", "", f"![关键帧总览]({contact_sheet})", ""])
    lines.extend(
        [
            "## 阅读顺序",
            "",
            "1. [timeline.md](timeline.md) — 按时间顺序并排阅读：屏幕文字 + 语音，推荐先看这个。",
            "2. [danmaku.md](danmaku.md) — 接口返回的全部弹幕原文（按出现时间；完整字段在 `danmaku.jsonl`）。",
            "3. [screen-text.md](screen-text.md) — 只看独立屏幕画面及其 OCR 文字，附关键帧图片。",
            "4. [transcript.md](transcript.md) — 只看完整语音转写，标出低置信语音段。",
            "5. [transcript.srt](transcript.srt) / [transcript.vtt](transcript.vtt) — 标准字幕文件，可导入播放器。",
            "6. [metadata.json](metadata.json) — 视频原始元数据（标题、作者、简介、标签等）。",
            "7. `raw/` — 机器可读的原始识别详情（词级时间、置信度、OCR 框、每帧得分、弹幕原始 protobuf）。",
            "8. [manifest.json](manifest.json) — 提取参数、覆盖率、文件清单与 SHA-256。",
            "",
            "## 视频信息",
            "",
            f"- 标题：{title}",
            f"- 作者：{metadata.get('uploader') or '未知'}",
            f"- 时长：{format_clock(duration)}（{duration:.2f} 秒）",
            f"- 来源站点：{metadata.get('extractor') or '未知'}",
            f"- 视频 ID：`{metadata.get('id') or '未知'}`",
        ]
    )
    if metadata.get("uploadDate"):
        lines.append(f"- 发布日期：{metadata['uploadDate']}")
    if metadata.get("viewCount") is not None:
        lines.append(f"- 播放：{metadata['viewCount']} · 点赞：{_fmt_count(metadata.get('likeCount'))} · 评论：{_fmt_count(metadata.get('commentCount'))}")
    lines.append(f"- 标签：{_fmt_list([str(t) for t in tags[:30]])}")
    chapters = metadata.get("chapters") or []
    if chapters:
        lines.append("- 章节：")
        for ch in chapters:
            start = format_clock(ch.get("start") or 0)
            lines.append(f"  - {start} {ch.get('title') or ''}")
    if description:
        lines.extend(["", "### 视频简介（原文）", "", description])
    if not visual_enabled:
        screen_status = "未启用（仅语音模式）"
    elif not settings.get("ocrEnabled"):
        screen_status = "未启用 OCR（--no-ocr）"
    elif ocr_error:
        screen_status = "OCR 未完成：" + str(ocr_error)
    elif screens:
        screen_status = "RapidOCR 本地识别"
    else:
        screen_status = "未识别出文字"
    if danmaku is None:
        danmaku_status = "未尝试"
    elif getattr(danmaku, "skipped", False):
        danmaku_status = "已跳过（--no-danmaku）"
    elif not getattr(danmaku, "available", False):
        danmaku_status = "未获取：" + str(getattr(danmaku, "error", "未知原因"))
    else:
        dm = danmaku
        delta = f"（当前分P接口声明 {dm.apiReportedCount}；整条稿件统计 {dm.statDanmaku}，可能含所有分P）"
        danmaku_status = (
            f"{len(dm.entries)} 条去重后原文，接口分段 {dm.fetchedSegments}/{dm.expectedSegments}；"
            f"原始 protobuf {dm.rawBytesTotal} 字节{delta}"
        )
    lines.extend(
        [
            "",
            "## 本次提取范围",
            "",
            "| 维度 | 提取结果 |",
            "| --- | --- |",
            f"| 音轨 → 文字 | {len(result.rawSegments)} 个语音段 → {len(result.cues)} 条短字幕；模型 `{result.model}` |",
            f"| 语音覆盖 | 首句 {format_clock(min((c['start'] for c in result.cues), default=0))}，末句结束 {format_clock(max((c['end'] for c in result.cues), default=0))} / 全长 {format_clock(duration)} |",
            f"| ASR 置信度 | {len(low)} 个原始语音段被标为低置信（avg_logprob < -0.8 或存在词概率 < 0.2；在 transcript/timeline 中用 ⚠ 标出） |",
            f"| 画面 | {'已启用' if visual_enabled else '未启用（仅语音模式）'}：{len(frames)} 张关键帧，{len(screens)} 个有文字的独立屏幕段 |",
            f"| 屏幕文字 | {screen_status} |",
            f"| B站弹幕 | {danmaku_status} |",
            f"| 视频分辨率上限 | {str(settings.get('videoHeightLimit')) + 'p' if settings.get('videoHeightLimit') else '—'}（抽样用于 OCR；不是原视频归档） |",
            f"| 保留原始媒体 | {_fmt_list(media_files) if media_files else '未保留（已跳过或仅语音模式；不会被压缩或转码，只有完整下载的音轨/视频流才会列在这里）'} |",
            "",
            "### 没有提取 / 无法保证的部分",
            "",
            "- 这是一份**内容索引**，不是完整视频副本：没有保留每一帧，没有保留背景音乐/音效本身，也没有自动提炼隐喻、情绪、氛围和讲课时的现场感。",
            "- 屏幕文字按语义变化抽样，连续动画或逐渐出现的细节可能没有被每一帧记录；未做多模态画面描述。",
            "- 语音只做转写，没有做人工校对；专业术语可能被同音误识别，标 ⚠ 的段落风险更高。",
            "- 弹幕仅针对B站普通视频；B站对未登录请求的热门视频可能只返回弹幕池的一部分。`manifest.json` 的 `danmaku` 字段如实记录接口返回数、当前分P接口声明数与整条稿件统计数（可能含所有分P）的差异，不会用抽样或摘要冒充全部；原始 protobuf 与 JSONL 均保留。",
            "- 本包没有生成摘要；如果后续把文本交给大模型，请让它引用本包的时间戳并回到原视频核对关键片段。",
            "",
            "## 文件清单",
            "",
            "```text",
            "README.md             本说明与覆盖范围",
            "timeline.md           语音 + 屏幕文字的按时间阅读版",
            "transcript.md         完整语音转写（逐句、带时间、⚠ 低置信标记）",
            "transcript.srt/.vtt   完整字幕",
            "danmaku.md            全部已取得弹幕的按时间可读版",
            "danmaku.jsonl         全部已取得弹幕的完整字段（每行一条）",
            "screen-text.md        关键屏幕 OCR 文字与对应图片",
            "metadata.json         视频元数据",
            "manifest.json         参数、覆盖率、校验和",
            "raw/                  词级 ASR、OCR 框、关键帧评分等原始数据",
            "frames/               关键帧 JPEG 与 contact_sheet.jpg",
            "```",
            "",
            "## 数据来源与隐私",
            "",
            "- 本包在本机生成：yt-dlp 只下载该视频的公开可访问音轨/视频流；faster-whisper、RapidOCR 与 PyAV 均在本机运行，不上传音频或画面。",
            "- 默认不读取浏览器 Cookie，不绕过登录、付费或 DRM；若用户显式设置 BILI_SESSDATA 环境变量，只用于请求B站弹幕接口，不会写入内容包。无法获取的音轨/画面/弹幕会明确记为缺失。",
            "- 本包包含原视频的完整转写与画面截图，可能受原视频版权约束；分享该提取包前请自行确认许可。",
            "",
        ]
    )
    _write_text(out_dir / "README.md", "\n".join(lines) + "\n")


def write_raw_and_subtitles(out_dir: Path, metadata: dict[str, Any], result: TranscriptionResult, frames: list[Keyframe], screens: list[dict[str, Any]], threshold: float) -> None:
    raw = out_dir / "raw"
    _write_json(
        raw / "transcript.json",
        {
            "schema": "transcript-raw/1",
            "requestedLanguage": metadata.get("requestedLanguage", "auto"),
            "languageDetected": result.languageDetected,
            "languageProbability": result.languageProbability,
            "duration": result.duration,
            "model": result.model,
            "device": result.device,
            "computeType": result.computeType,
            "elapsedSeconds": result.elapsedSeconds,
            "lowConfidenceThreshold": threshold,
            "lowConfidenceWordProbabilityThreshold": 0.2,
            "lowConfidenceSegmentIds": low_confidence_segments(result, threshold),
            "rawSegments": result.rawSegments,
            "cues": result.cues,
        },
    )
    _write_json(
        raw / "ocr_frames.json",
        {
            "schema": "ocr-frames/1",
            "frames": [frame.to_dict() for frame in frames],
            "screenSegments": screens,
        },
    )
    _write_text(out_dir / "transcript.srt", to_srt(result.cues))
    _write_text(out_dir / "transcript.vtt", to_vtt(result.cues))


def write_metadata(out_dir: Path, metadata: dict[str, Any], generated_at: str) -> None:
    data = dict(metadata)
    data["extractedAt"] = generated_at
    _write_json(out_dir / "metadata.json", data)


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


def write_manifest(
    out_dir: Path,
    metadata: dict[str, Any],
    result: TranscriptionResult,
    frames: list[Keyframe],
    screens: list[dict[str, Any]],
    *,
    generated_at: str,
    settings: dict[str, Any],
    ocr_error: str | None,
    visual_enabled: bool,
    contact_sheet: str | None,
    media_files: list[str],
    elapsed_seconds: float,
    danmaku: Any = None,
) -> dict[str, Any]:
    duration = float(metadata.get("duration") or result.duration or 0)
    speech_end = max((c["end"] for c in result.cues), default=0.0)
    low = low_confidence_segments(result)
    files = file_manifest(out_dir)
    manifest = {
        "schema": PACK_SCHEMA,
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
        "settings": settings,
        "transcript": {
            "rawSegmentCount": len(result.rawSegments),
            "cueCount": len(result.cues),
            "coveredStart": min((c["start"] for c in result.cues), default=None),
            "coveredEnd": round(speech_end, 3),
            "duration": result.duration,
            "coverageRatio": round(min(1.0, speech_end / duration), 4) if duration > 0 else None,
            "languageDetected": result.languageDetected,
            "languageProbability": result.languageProbability,
            "model": result.model,
            "device": result.device,
            "computeType": result.computeType,
            "elapsedSeconds": result.elapsedSeconds,
            "lowConfidenceThreshold": -0.8,
            "lowConfidenceWordProbabilityThreshold": 0.2,
            "lowConfidenceSegmentCount": len(low),
            "lowConfidenceSegmentIds": low,
        },
        "visuals": {
            "enabled": visual_enabled,
            "keyframeCount": len(frames),
            "ocrFrameCount": sum(1 for f in frames if f.ocrLines),
            "screenSegmentCount": len(screens),
            "contactSheet": contact_sheet,
            "ocrError": ocr_error,
            "note": "Representative keyframes only; not every frame is retained. OCR text may contain recognition errors; audio/subjective qualities are not captured.",
        },
        "danmaku": danmaku.summary() if danmaku is not None else None,
        "mediaFiles": media_files,
        "files": files,
        "elapsedSeconds": round(elapsed_seconds, 2),
    }
    _write_json(out_dir / "manifest.json", manifest)
    return manifest


def iso_now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")
