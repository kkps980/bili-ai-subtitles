"""Unit tests for the video content extractor (no network/model needed)."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from videopack.report import write_screen_text_md, write_timeline_md, write_transcript_md
from videopack.source import normalize_metadata
from videopack.transcribe import TranscriptionResult, low_confidence_for_cue, low_confidence_segments
from videopack.visuals import Keyframe, build_screen_segments, group_ocr_lines


class OcrGroupingTests(unittest.TestCase):
    def test_groups_same_row_left_to_right_and_filters_low_score(self):
        raw = [
            [[[400, 20], [460, 20], [460, 40], [400, 40]], "hello", 0.99],
            [[[10, 21], [100, 21], [100, 40], [10, 40]], "world", 0.98],
            [[[10, 100], [300, 100], [300, 125], [10, 125]], "第二行", 0.95],
            [[[10, 200], [50, 200], [50, 215], [10, 215]], "noise", 0.1],
        ]
        lines, text = group_ocr_lines(raw)
        self.assertEqual([line["text"] for line in lines], ["world hello", "第二行"])
        self.assertEqual(text, "world hello\n第二行")
        self.assertTrue(all(line["score"] >= 0.3 for line in lines))

    def test_empty_ocr(self):
        self.assertEqual(group_ocr_lines(None), ([], ""))


class ScreenSegmentTests(unittest.TestCase):
    @staticmethod
    def frame(time, text):
        return Keyframe(index=1, time=time, path=f"frames/{time}.jpg", width=1, height=1, ocrText=text, ocrLines=[{"text": text, "score": 0.9}])

    def test_dedupes_similar_consecutive_screen_text_and_keeps_changes(self):
        frames = [
            self.frame(0.0, "第一章 环境规划"),
            self.frame(8.0, "第一章  环境规划"),  # same screen after cursor flicker
            self.frame(20.0, "第二章 安装Docker"),
            self.frame(30.0, ""),                 # blank OCR frame should not break screen state
            self.frame(40.0, "第二章 安装 Docker 并启动服务"),
        ]
        screens = build_screen_segments(frames, duration=60.0)
        self.assertEqual(screens[0]["start"], 0.0)
        self.assertEqual(screens[0]["end"], 20.0)
        self.assertEqual(screens[1]["start"], 20.0)
        self.assertEqual(screens[1]["end"], 40.0)
        self.assertEqual(screens[2]["start"], 40.0)
        self.assertEqual(screens[2]["end"], 60.0)
        self.assertEqual(screens[0]["image"], "frames/0.0.jpg")
        self.assertEqual([s["index"] for s in screens], [1, 2, 3])


class TranscriptConfidenceTests(unittest.TestCase):
    def result(self):
        return TranscriptionResult(
            rawSegments=[
                {"id": 0, "start": 0.0, "end": 2.0, "text": "你好", "avgLogprob": -0.2},
                {"id": 1, "start": 2.0, "end": 5.0, "text": "Kubberadm", "avgLogprob": -1.3},
                {
                    "id": 2,
                    "start": 5.0,
                    "end": 8.0,
                    "text": "loadable",
                    "avgLogprob": -0.25,
                    "words": [{"start": 5.0, "end": 6.0, "text": " load", "probability": 0.02}],
                },
            ],
            cues=[
                {"start": 0.0, "end": 2.0, "text": "你好"},
                {"start": 2.0, "end": 5.0, "text": "Kubberadm"},
                {"start": 5.0, "end": 8.0, "text": "loadable"},
            ],
        )

    def test_flags_low_segment_and_low_word_probability(self):
        result = self.result()
        self.assertEqual(low_confidence_segments(result), [1, 2])
        self.assertFalse(low_confidence_for_cue(result.cues[0], result))
        self.assertTrue(low_confidence_for_cue(result.cues[1], result))
        self.assertTrue(low_confidence_for_cue(result.cues[2], result))


class MetadataNormalizationTests(unittest.TestCase):
    def test_drops_signed_urls_and_keeps_safe_summary(self):
        raw = {
            "id": "BV1xx",
            "title": "演示视频",
            "duration": 123.4,
            "description": "简介",
            "uploader": "UP",
            "formats": [{"url": "https://cdn.example/expiring?token=secret"}],
            "chapters": [{"start_time": 0.0, "end_time": 10.0, "title": "开场"}],
            "tags": ["教程", "测试"],
            "subtitles": {"zh": [{"url": "https://example/sub"}]},
            "webpage_url": "https://www.bilibili.com/video/BV1xx",
        }
        meta = normalize_metadata(raw, "https://www.bilibili.com/video/BV1xx")
        self.assertEqual(meta["title"], "演示视频")
        self.assertEqual(meta["duration"], 123.4)
        self.assertEqual(meta["chapters"][0]["title"], "开场")
        self.assertNotIn("formats", meta)
        self.assertNotIn("https://cdn.example", str(meta))
        self.assertEqual(meta["availableSubtitleLanguages"], ["zh"])


class MarkdownRenderingTests(unittest.TestCase):
    def test_renders_transcript_timeline_and_screen_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            metadata = {"title": "演示视频", "url": "https://example.com/v", "webpageUrl": "https://example.com/v", "duration": 12.0, "requestedLanguage": "zh"}
            result = TranscriptionResult(
                rawSegments=[
                    {"id": 0, "start": 0.0, "end": 2.0, "text": "开场", "avgLogprob": -0.1},
                    {"id": 1, "start": 2.0, "end": 5.0, "text": "低置信内容", "avgLogprob": -1.2},
                ],
                cues=[{"start": 0.0, "end": 2.0, "text": "开场"}, {"start": 2.0, "end": 5.0, "text": "低置信内容"}],
                languageDetected="zh",
                duration=12.0,
            )
            frames = [Keyframe(index=1, time=0.0, path="frames/a.jpg", width=1280, height=720, ocrText="第一章", ocrLines=[{"text": "第一章", "score": 0.95}])]
            screens = build_screen_segments(frames, duration=12.0)
            write_transcript_md(out, metadata, result, -0.8)
            write_screen_text_md(out, metadata, frames, screens, None)
            write_timeline_md(out, metadata, result, screens, -0.8)
            transcript = (out / "transcript.md").read_text(encoding="utf-8")
            timeline = (out / "timeline.md").read_text(encoding="utf-8")
            screen = (out / "screen-text.md").read_text(encoding="utf-8")
            self.assertIn("完整转写稿", transcript)
            self.assertIn("低置信内容 ⚠", transcript)
            self.assertNotIn("开场 ⚠", transcript)
            self.assertIn("同步时间线", timeline)
            self.assertIn("第一章", screen)
            self.assertIn("frames/a.jpg", screen)


if __name__ == "__main__":
    unittest.main()
