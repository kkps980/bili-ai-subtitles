"""Small dependency-free tests for URL identity and cue building."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bilibili import BilibiliUrlError, canonicalize_url
from captioner import cues_from_segment, finalize_cues, to_srt, to_vtt


class BilibiliUrlTests(unittest.TestCase):
    def test_canonical_identity(self):
        ref = canonicalize_url(
            "https://www.bilibili.com/video/BV1cK4y1L7Am/?spm_id_from=333.788.player.switch&vd_source=abc&p=5"
        )
        self.assertEqual(ref.video_id, "BV1cK4y1L7Am")
        self.assertEqual(ref.page, 5)
        self.assertEqual(ref.canonical_url, "https://www.bilibili.com/video/BV1cK4y1L7Am/?p=5")
        self.assertEqual(ref.key, "BV1cK4y1L7Am:p5")

    def test_part_defaults_to_one(self):
        self.assertEqual(canonicalize_url("https://www.bilibili.com/video/BV1cK4y1L7Am/?p=abc").page, 1)

    def test_rejects_other_hosts(self):
        with self.assertRaises(BilibiliUrlError):
            canonicalize_url("https://evil.example/video/BV1cK4y1L7Am/?p=1")
        with self.assertRaises(BilibiliUrlError):
            canonicalize_url("file:///C:/secret.mp4")
        with self.assertRaises(BilibiliUrlError):
            canonicalize_url("https://www.bilibili.com/bangumi/play/ss123")


class CaptionerTests(unittest.TestCase):
    def test_chinese_words_become_short_cues(self):
        # ~40 Chinese characters: must be split into more than one readable line.
        chars = list("同学们大家好欢迎来到本次课程今天我们学习使用Kubernetes部署容器化应用首先要了解集群的基本概念")
        words = [
            SimpleNamespace(word=ch, start=i * 0.18, end=(i + 1) * 0.18) for i, ch in enumerate(chars)
        ]
        segment = SimpleNamespace(start=0.0, end=len(chars) * 0.18, text="".join(chars), words=words)
        cues = cues_from_segment(segment, "zh")
        self.assertGreaterEqual(len(cues), 2)
        for cue in cues:
            self.assertLessEqual(len(cue["text"]), 24)
            self.assertGreater(cue["end"], cue["start"])
            self.assertTrue(cue["text"])
        self.assertEqual("".join(cue["text"] for cue in cues), "".join(chars))
        self.assertLessEqual(cues[0]["start"], 0.001)

    def test_strong_punctuation_can_end_a_cue(self):
        tokens = ["你好", "。", "这是", "测试", "。"]
        words = [
            SimpleNamespace(word=t, start=i * 0.5, end=i * 0.5 + 0.4) for i, t in enumerate(tokens)
        ]
        segment = SimpleNamespace(start=0.0, end=2.4, text="".join(tokens), words=words)
        cues = cues_from_segment(segment, "zh")
        self.assertEqual([c["text"] for c in cues], ["你好。", "这是测试。"])

    def test_latin_spacing_and_width(self):
        words = [
            SimpleNamespace(word=w, start=i * 0.3, end=i * 0.3 + 0.25)
            for i, w in enumerate([" Kubernetes", " is", " a", " container", " orchestration", " system", "."])
        ]
        segment = SimpleNamespace(start=0.0, end=2.1, text=" Kubernetes is a container orchestration system.", words=words)
        cues = cues_from_segment(segment, "en")
        self.assertEqual(" ".join(c["text"] for c in cues), "Kubernetes is a container orchestration system.")

    def test_fallback_without_word_timestamps(self):
        segment = SimpleNamespace(start=5.0, end=15.0, text="第一句话讲概念。第二句话讲环境规划，然后开始安装集群。最后总结。")
        cues = cues_from_segment(segment, "zh")
        self.assertGreaterEqual(len(cues), 2)
        self.assertEqual(cues[0]["start"], 5.0)
        self.assertAlmostEqual(cues[-1]["end"], 15.0)
        self.assertLessEqual(cues[-1]["start"], cues[-1]["end"])
        for cue in cues:
            self.assertLessEqual(cues[0]["start"], cue["start"])
        for left, right in zip(cues, cues[1:]):
            self.assertLessEqual(left["end"], right["start"] + 0.001)

    def test_finalize_extends_short_pause(self):
        cues = [
            {"start": 0.0, "end": 1.0, "text": "一"},
            {"start": 1.4, "end": 2.0, "text": "二"},
            {"start": 4.0, "end": 5.0, "text": "三"},
        ]
        final = finalize_cues(cues, duration=10.0)
        self.assertAlmostEqual(final[0]["end"], 1.4)
        self.assertAlmostEqual(final[1]["end"], 2.0)
        self.assertGreater(final[2]["end"], 5.0)
        self.assertIn("00:00:00,000 -->", to_srt(final))
        self.assertTrue(to_vtt(final).startswith("WEBVTT"))
        self.assertEqual(to_srt([]), "")


if __name__ == "__main__":
    unittest.main()
