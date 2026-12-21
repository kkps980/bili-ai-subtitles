"""Offline tests for the browser-backed Douyin helper."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from videopack import douyin


class DouyinLinkTests(unittest.TestCase):
    def test_detects_douyin_hosts_and_non_douyin_hosts(self):
        self.assertTrue(douyin.is_douyin_url("https://www.douyin.com/video/7721167059354144038"))
        self.assertTrue(douyin.is_douyin_url("https://v.douyin.com/u3PXhpQJ4cE/"))
        self.assertFalse(douyin.is_douyin_url("https://www.bilibili.com/video/BV1cK4y1L7Am/"))
        self.assertFalse(douyin.is_douyin_url("https://notdouyin.com/video/1"))

    def test_resolves_direct_and_modal_links_without_network(self):
        video_id, canonical = douyin.resolve_video_id("https://www.douyin.com/video/7721167059354144038?previous_page=x")
        self.assertEqual(video_id, "7721167059354144038")
        self.assertEqual(canonical, "https://www.douyin.com/video/7721167059354144038")
        video_id, canonical = douyin.resolve_video_id("https://www.douyin.com/jingxuan?modal_id=7721167059354144038")
        self.assertEqual(video_id, "7721167059354144038")
        self.assertEqual(canonical, "https://www.douyin.com/video/7721167059354144038")

    def test_feed_url_without_video_id_is_rejected(self):
        with self.assertRaises(douyin.DouyinError):
            douyin.resolve_video_id("https://www.douyin.com/jingxuan")


class DouyinAudioChoiceTests(unittest.TestCase):
    def test_prefers_audio_only_and_orders_direct_urls(self):
        detail = {
            "video": {
                "bit_rate_audio": [{
                    "audio_meta": {
                        "size": 22900757,
                        "bitrate": 194929,
                        "url_list": {
                            "backup_url": "https://backup.example/audio",
                            "main_url": "https://main.example/audio",
                            "fallback_url": "https://www.douyin.com/aweme/v1/play/",
                        },
                    },
                }],
                "bit_rate": [{
                    "bit_rate": 1,
                    "play_addr": {"url_list": ["https://video.example/1"]},
                }],
            },
        }
        candidates = douyin._audio_candidates(detail)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["kind"], "audio")
        self.assertEqual(candidates[0]["suffix"], ".m4a")
        self.assertEqual(candidates[0]["size"], 22900757)
        self.assertEqual(candidates[0]["urls"][0], "https://main.example/audio")
        self.assertIn("https://backup.example/audio", candidates[0]["urls"])

    def test_falls_back_to_lowest_bitrate_muxed_video(self):
        detail = {
            "video": {
                "bit_rate_audio": [],
                "bit_rate": [
                    {"bit_rate": 2500000, "play_addr": {"url_list": ["https://video.example/high"]}},
                    {"bit_rate": 550000, "play_addr": {"url_list": ["https://video.example/low"]}},
                ],
            },
        }
        candidates = douyin._audio_candidates(detail)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["kind"], "video")
        self.assertEqual(candidates[0]["suffix"], ".mp4")
        self.assertEqual(candidates[0]["urls"], ["https://video.example/low"])

    def test_missing_audio_and_video_raises(self):
        with self.assertRaises(douyin.DouyinError):
            douyin._audio_candidates({"video": {"bit_rate_audio": [], "bit_rate": []}})


if __name__ == "__main__":
    unittest.main()
