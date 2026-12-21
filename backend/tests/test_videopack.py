"""Unit tests for the text-only video extractor (no network/model needed)."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from videopack.cli import build_parser
from videopack.report import plain_text, write_text_pack
from videopack.source import normalize_metadata
from videopack.transcribe import TranscriptionResult, low_confidence_for_cue, low_confidence_segments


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


class TextPackTests(unittest.TestCase):
    def result(self):
        return TranscriptionResult(
            rawSegments=[
                {"id": 0, "start": 0.0, "end": 2.0, "text": "开场", "avgLogprob": -0.1},
                {"id": 1, "start": 2.0, "end": 5.0, "text": "低置信内容", "avgLogprob": -1.2},
                {"id": 2, "start": 5.0, "end": 7.0, "text": "结尾", "avgLogprob": -0.1},
            ],
            cues=[
                {"start": 0.0, "end": 2.0, "text": "开场"},
                {"start": 2.0, "end": 5.0, "text": "低置信内容"},
                {"start": 5.0, "end": 7.0, "text": "结尾"},
            ],
            languageDetected="zh",
            duration=12.0,
            model="demo-model",
        )

    def test_plain_text_contains_all_cues_without_metadata(self):
        text = plain_text(self.result())
        self.assertEqual(text.splitlines(), ["开场", "低置信内容", "结尾"])
        self.assertNotIn("-->", text)
        self.assertNotIn("演示视频", text)

    def test_writes_only_text_files_and_a_small_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            metadata = {
                "title": "演示视频",
                "originalUrl": "https://example.com/v",
                "webpageUrl": "https://example.com/v",
                "duration": 12.0,
                "uploader": "UP",
                "requestedLanguage": "zh",
            }
            manifest = write_text_pack(
                out,
                metadata,
                self.result(),
                generated_at="2026-01-01T00:00:00+08:00",
                settings={"mode": "text-only", "languageRequested": "zh"},
                elapsed_seconds=1.5,
            )

            self.assertEqual(
                sorted(path.name for path in out.iterdir()),
                ["manifest.json", "transcript.srt", "transcript.txt", "transcript.vtt"],
            )
            self.assertFalse((out / "media").exists())
            self.assertFalse((out / "frames").exists())
            self.assertFalse((out / "raw").exists())
            self.assertFalse((out / "danmaku.md").exists())

            text = (out / "transcript.txt").read_text(encoding="utf-8")
            self.assertEqual(text.splitlines(), ["开场", "低置信内容", "结尾"])
            srt = (out / "transcript.srt").read_text(encoding="utf-8")
            self.assertIn("00:00:00,000 --> 00:00:02,000", srt)
            self.assertIn("低置信内容", srt)
            vtt = (out / "transcript.vtt").read_text(encoding="utf-8")
            self.assertTrue(vtt.startswith("WEBVTT"))

            self.assertEqual(manifest["schema"], "video-text-transcript/1")
            self.assertEqual(manifest["source"]["title"], "演示视频")
            self.assertEqual(manifest["settings"]["mode"], "text-only")
            self.assertEqual(manifest["textFile"], "transcript.txt")
            self.assertEqual(manifest["subtitleFiles"], ["transcript.srt", "transcript.vtt"])
            transcript = manifest["transcript"]
            self.assertEqual(transcript["cueCount"], 3)
            self.assertEqual(transcript["rawSegmentCount"], 3)
            self.assertEqual(transcript["characterCount"], len("开场低置信内容结尾"))
            self.assertEqual(transcript["lowConfidenceSegmentCount"], 1)
            self.assertEqual(transcript["lowConfidenceSegmentIds"], [1])
            self.assertEqual(
                [entry["path"] for entry in manifest["files"]],
                ["transcript.srt", "transcript.txt", "transcript.vtt"],
            )
            self.assertNotIn("visuals", manifest)
            self.assertNotIn("danmaku", manifest)
            self.assertNotIn("mediaFiles", manifest)

    def test_cli_has_only_text_options(self):
        parsed = build_parser().parse_args(["https://example.com/v"])
        self.assertEqual(parsed.language, "zh")
        for removed in ("no_visual", "no_ocr", "no_danmaku", "keep_media", "video_height", "max_frames"):
            self.assertFalse(hasattr(parsed, removed), removed)


if __name__ == "__main__":
    unittest.main()
