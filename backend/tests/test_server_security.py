"""Security checks for the loopback HTTP API's Origin guard.

Run the backend on 127.0.0.1:8765 before this test. It is a live smoke test
rather than an in-process TestClient test so it also exercises the real
middleware ordering used by uvicorn.
"""
from __future__ import annotations

import json
import unittest
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8765"


def request(path: str, origin: str | None = None, method: str = "GET") -> tuple[int, dict[str, str], bytes]:
    headers = {"Origin": origin} if origin else {}
    req = urllib.request.Request(BASE + path, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read()
    except urllib.error.HTTPError as error:
        return error.code, {k.lower(): v for k, v in error.headers.items()}, error.read()


class OriginGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            urllib.request.urlopen(BASE + "/api/health", timeout=1).close()
        except Exception as exc:
            raise unittest.SkipTest(f"backend is not running on {BASE}: {exc}") from exc

    def test_health_without_origin_allows_local_clients(self):
        status, _headers, body = request("/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body).get("ok"))

    def test_extension_origin_is_allowed(self):
        status, headers, _body = request("/api/health", origin="chrome-extension://abcdefghijklmnop")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("access-control-allow-origin"), "chrome-extension://abcdefghijklmnop")

    def test_local_docs_origin_is_allowed(self):
        status, _headers, _body = request("/api/health", origin="http://127.0.0.1:8765")
        self.assertEqual(status, 200)

    def test_ordinary_website_origin_is_rejected(self):
        status, _headers, body = request("/api/health", origin="https://example.com")
        self.assertEqual(status, 403)
        self.assertIn("只允许浏览器扩展", json.loads(body).get("detail", ""))

    def test_opaque_null_origin_is_rejected(self):
        status, _headers, _body = request("/api/health", origin="null")
        self.assertEqual(status, 403)

    def test_cross_site_preflight_is_not_granted(self):
        status, headers, _body = request("/api/jobs", origin="https://example.com", method="OPTIONS")
        self.assertEqual(status, 403)
        self.assertNotIn("access-control-allow-origin", headers)

    def test_extension_preflight_is_granted(self):
        req = urllib.request.Request(
            BASE + "/api/jobs",
            headers={
                "Origin": "chrome-extension://abcdefghijklmnop",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
            method="OPTIONS",
        )
        with urllib.request.urlopen(req, timeout=5) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers.get("Access-Control-Allow-Origin"), "chrome-extension://abcdefghijklmnop")


if __name__ == "__main__":
    unittest.main()
