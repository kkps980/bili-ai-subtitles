"""Offline checks for the standalone browser GUI server helpers."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from videopack.webgui import _interpret_line, _normalize_cookie, _summarize_manifest, _validate_url_and_language


class WebGuiProgressTests(unittest.TestCase):
    def test_progress_stage_and_log_are_updated(self):
        job = {"logs": [], "warnings": [], "progress": 0.0, "stage": "", "message": ""}
        _interpret_line(job, "3/4 本地语音识别（faster-whisper，CPU）…")
        self.assertEqual(job["stage"], "语音转写")
        _interpret_line(job, "  识别进度 00:10 / 01:16")
        self.assertGreater(job["progress"], 15)
        self.assertLess(job["progress"], 95)
        _interpret_line(job, "  语音转写完成: 3 个语音段 → 4 条短字幕")
        self.assertGreaterEqual(job["progress"], 95)
        _interpret_line(job, "4/4 写入文字稿…")
        self.assertEqual(job["stage"], "写入文字稿")
        self.assertGreaterEqual(job["progress"], 97)
        self.assertIn("写入文字稿", job["message"])
        self.assertTrue(job["logs"])


class WebGuiManifestTests(unittest.TestCase):
    def test_summary_contains_only_text_outputs(self):
        manifest = {
            "source": {"title": "演示视频", "duration": 12.0},
            "transcript": {
                "cueCount": 3, "characterCount": 17, "lowConfidenceSegmentCount": 1,
                "languageDetected": "zh", "duration": 12.0,
            },
        }
        summary = _summarize_manifest(manifest)
        self.assertEqual(summary["cues"], 3)
        self.assertEqual(summary["characters"], 17)
        self.assertEqual(summary["lowConfidenceSegments"], 1)
        self.assertEqual(summary["durationSeconds"], 12.0)
        self.assertFalse(summary["saved"])
        self.assertIsNone(summary["outputDir"])
        self.assertNotIn("transcript", summary)
        self.assertNotIn("subtitles", summary)
        self.assertNotIn("vtt", summary)
        self.assertNotIn("keyframes", summary)
        self.assertNotIn("danmaku", summary)
        self.assertNotIn("mediaFiles", summary)
        out = Path("E:/example/outputs/demo")
        saved = _summarize_manifest(manifest, out)
        self.assertTrue(saved["saved"])
        self.assertEqual(saved["outputDir"], str(out))


class WebGuiInputTests(unittest.TestCase):
    def test_accepts_url_and_language(self):
        self.assertEqual(_validate_url_and_language(" https://example.com/v ", "auto"), ("https://example.com/v", "auto"))
        self.assertEqual(_validate_url_and_language("https://example.com/v", "xx")[1], "zh")

    def test_rejects_empty_and_oversized_url(self):
        with self.assertRaises(ValueError):
            _validate_url_and_language("   ", "zh")
        with self.assertRaises(ValueError):
            _validate_url_and_language("https://example.com/" + "a" * 2100, "zh")

    def test_cookie_is_optional_and_normalized(self):
        self.assertIsNone(_normalize_cookie(None))
        self.assertIsNone(_normalize_cookie("   "))
        self.assertEqual(_normalize_cookie("Cookie: SESSDATA=abc; bili_jct=def\n"), "SESSDATA=abc; bili_jct=def")
        self.assertEqual(_normalize_cookie("SESSDATA=abc; bili_jct=def"), "SESSDATA=abc; bili_jct=def")
        with self.assertRaises(ValueError):
            _normalize_cookie("x" * 40000)


if __name__ == "__main__":
    unittest.main()
