"""Offline tests for the Bilibili subtitle cache TTL and size policy."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import config
import jobs
from bilibili import VideoRef


class CachePolicyTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_cache_dir = config.CACHE_DIR
        self._old_ttl = config.CACHE_TTL_DAYS
        self._old_max_files = config.CACHE_MAX_FILES
        self._old_max_bytes = config.CACHE_MAX_BYTES
        config.CACHE_DIR = Path(self._tmp.name)
        config.CACHE_TTL_DAYS = 30.0
        config.CACHE_MAX_FILES = 200
        config.CACHE_MAX_BYTES = 50 * 1024 * 1024
        self.manager = jobs.JobManager.__new__(jobs.JobManager)
        self.manager._lock = threading.RLock()
        self.manager._last_cache_prune = 0.0
        self.ref = VideoRef("BV1test", 1, "https://www.bilibili.com/video/BV1test", "BV1test:1")
        self.language = "zh"
        self.model = "test-model"

    def tearDown(self):
        config.CACHE_DIR = self._old_cache_dir
        config.CACHE_TTL_DAYS = self._old_ttl
        config.CACHE_MAX_FILES = self._old_max_files
        config.CACHE_MAX_BYTES = self._old_max_bytes
        self._tmp.cleanup()

    def _cache_path(self):
        return self.manager._cache_path(self.ref.key, self.language, self.model)

    def _write(self, created_at, key=None, language=None, model=None):
        path = self._cache_path() if key is None else self.manager._cache_path(key, language, model)
        data = {
            "schema": jobs.CACHE_SCHEMA,
            "videoKey": key or self.ref.key,
            "url": self.ref.canonical_url,
            "title": "test",
            "duration": 10.0,
            "language": language or self.language,
            "model": model or self.model,
            "cues": [{"start": 0.0, "end": 1.0, "text": "测试"}],
            "createdAt": created_at,
        }
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def test_read_cache_removes_expired_entry(self):
        path = self._write(time.time() - 31 * 86400)
        self.assertIsNone(self.manager._read_cache(path, self.ref, self.language, self.model))
        self.assertFalse(path.exists())

    def test_fresh_cache_entry_still_loads(self):
        path = self._write(time.time() - 86400)
        data = self.manager._read_cache(path, self.ref, self.language, self.model)
        self.assertIsNotNone(data)
        self.assertEqual(data["title"], "test")

    def test_prune_removes_expired_and_oldest_over_count(self):
        expired = self._write(time.time() - 31 * 86400, key="BV1expired:1", language="zh", model=self.model)
        older = self._write(time.time() - 2 * 86400, key="BV1older:1", language="zh", model=self.model)
        newest = self._write(time.time() - 3600, key="BV1newer:1", language="zh", model=self.model)
        config.CACHE_MAX_FILES = 1
        result = self.manager.prune_cache()
        self.assertEqual(result["removed"], 2)
        self.assertFalse(expired.exists())
        self.assertFalse(older.exists())
        self.assertTrue(newest.exists())
        stats = self.manager.cache_stats()
        self.assertEqual(stats["count"], 1)
        self.assertGreater(stats["bytes"], 0)
        self.assertEqual(stats["ttlDays"], 30.0)
        self.assertEqual(stats["maxFiles"], 1)

    def test_prune_removes_oldest_when_byte_cap_exceeded(self):
        first = self._write(time.time() - 7200, key="BV1first:1", language="zh", model=self.model)
        second = self._write(time.time() - 3600, key="BV1second:1", language="zh", model=self.model)
        # Enough for either file individually, but not both together.
        config.CACHE_MAX_BYTES = first.stat().st_size + second.stat().st_size - 1
        self.manager.prune_cache()
        self.assertFalse(first.exists())
        self.assertTrue(second.exists())

    def test_clear_cache_only_removes_v1_files(self):
        cache = self._write(time.time())
        stale_tmp = Path(self._tmp.name) / "v1_stale.json.tmp"
        stale_tmp.write_text("tmp", encoding="utf-8")
        unrelated = Path(self._tmp.name) / "other.txt"
        unrelated.write_text("keep", encoding="utf-8")
        result = self.manager.clear_cache()
        self.assertEqual(result["removed"], 2)
        self.assertFalse(cache.exists())
        self.assertFalse(stale_tmp.exists())
        self.assertTrue(unrelated.exists())
        self.assertEqual(self.manager.cache_stats()["count"], 0)


if __name__ == "__main__":
    unittest.main()
