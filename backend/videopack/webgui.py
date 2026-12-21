"""Standalone local browser GUI for video-to-text transcription.

Run:
    backend\\.venv\\Scripts\\python.exe backend\\videopack\\webgui.py --open

The server binds to 127.0.0.1 only. The browser page lets the user paste a
video URL, watch a queued/running transcription with live progress, then read
and copy the transcript in the page. Jobs are processed one at a time.
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse
from urllib.request import urlopen

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config  # noqa: E402
from videopack import __version__  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
WEBUI_DIR = Path(__file__).resolve().parent / "webui"
EXTRACT_SCRIPT = ROOT / "extract_video.py"
DEFAULT_PORT = 8790
MAX_LOGS = 160
MAX_BODY_BYTES = 64 * 1024
MAX_ARTIFACT_BYTES = 5 * 1024 * 1024
ARTIFACT_EXTENSIONS = {".txt", ".srt", ".vtt", ".json"}
ARTIFACT_NAMES = ("transcript.txt", "transcript.srt", "transcript.vtt", "manifest.json")
LANGUAGES = ("zh", "auto", "en", "ja", "ko")


def _now_ms() -> int:
    return int(time.time() * 1000)


def _snapshot(job: dict[str, Any], *, include_logs: bool = True) -> dict[str, Any]:
    data = {
        "id": job["id"],
        "state": job["state"],
        "stage": job["stage"],
        "progress": round(float(job["progress"]), 1),
        "message": job["message"],
        "url": job["url"],
        "options": {"language": job["language"]},
        "createdAt": job["createdAt"],
        "startedAt": job.get("startedAt"),
        "finishedAt": job.get("finishedAt"),
        "elapsedSeconds": round(((job.get("finishedAt") or _now_ms()) - job["createdAt"]) / 1000, 1),
        "result": job.get("result"),
        "error": job.get("error"),
        "outputDir": job.get("outputDir"),
    }
    if include_logs:
        data["logs"] = list(job.get("logs") or [])
    return data


def _interpret_line(job: dict[str, Any], raw_line: str) -> None:
    """Update a job's stage/progress estimate from CLI stdout lines."""
    line = raw_line.replace("\r", "").strip()
    if not line or re.fullmatch(r"[-=]{5,}", line):
        return
    logs = job["logs"]
    logs.append({"at": _now_ms(), "text": line[:2000]})
    if len(logs) > MAX_LOGS:
        del logs[: len(logs) - MAX_LOGS]
    job["message"] = line[:500]

    def advance(percent: float, stage: str | None = None) -> None:
        job["progress"] = max(float(job["progress"]), max(0.0, min(99.0, percent)))
        if stage:
            job["stage"] = stage

    match = re.match(r"^(\d)/4\s+(.+)$", line)
    if match:
        step = int(match[1])
        labels = {1: "读取视频信息", 2: "下载临时音轨", 3: "语音转写", 4: "写入文字稿"}
        job["stage"] = labels.get(step, match[2])
        base = {1: 1, 2: 5, 3: 15, 4: 97}.get(step, 0)
        job["progress"] = max(float(job["progress"]), base)
        return
    if "正在加载语音模型" in line:
        advance(15, "加载语音模型")
        return
    match = re.search(r"下载音轨\s+(\d+)%", line)
    if match:
        advance(5 + 10 * int(match[1]) / 100, "下载临时音轨")
        return
    match = re.search(r"识别进度\s+(\d+):(\d+)\s*/\s*(\d+):(\d+)", line)
    if match:
        done = int(match[1]) * 60 + int(match[2])
        total = int(match[3]) * 60 + int(match[4])
        advance(15 + 80 * (min(1.0, done / total) if total > 0 else 0.0), "语音转写")
        return
    if "语音转写完成" in line:
        advance(95, "转写完成")
        return
    if "写入文字稿" in line:
        advance(97, "写入文字稿")
        return
    if "转写完成" in line:
        advance(99, "完成")


def _summarize_manifest(manifest: dict[str, Any], output_dir: Path | None = None) -> dict[str, Any]:
    transcript = manifest.get("transcript") or {}
    source = manifest.get("source") or {}
    return {
        "ok": True,
        "title": str(source.get("title") or ""),
        "saved": output_dir is not None,
        "outputDir": str(output_dir) if output_dir is not None else None,
        "cues": int(transcript.get("cueCount") or 0),
        "characters": int(transcript.get("characterCount") or 0),
        "lowConfidenceSegments": int(transcript.get("lowConfidenceSegmentCount") or 0),
        "durationSeconds": float(source.get("duration") or transcript.get("duration") or 0),
        "language": str(transcript.get("languageDetected") or ""),
    }


def _safe_id(raw: Any) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", str(raw or "video")).strip("._-")
    return (safe or "video")[:90]


def _next_empty_dir(base: Path) -> Path:
    if not base.exists() or not any(base.iterdir()):
        base.mkdir(parents=True, exist_ok=True)
        return base
    for index in range(2, 1000):
        candidate = base.with_name(f"{base.name}_{index}")
        if not candidate.exists() or not any(candidate.iterdir()):
            candidate.mkdir(parents=True, exist_ok=True)
            return candidate
    raise RuntimeError(f"无法为输出创建唯一目录：{base}")


def _validate_url_and_language(url_value: Any, language_value: Any) -> tuple[str, str]:
    url = url_value.strip() if isinstance(url_value, str) else ""
    if not url or len(url) > 2048:
        raise ValueError("请填写不超过 2048 个字符的视频链接。")
    language = language_value if language_value in LANGUAGES else "zh"
    return url, language


def _normalize_cookie(raw: Any) -> str | None:
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if text.lower().startswith("cookie:"):
        text = text[7:].strip()
    text = " ".join(line.strip() for line in text.splitlines() if line.strip())
    if not text:
        return None
    if len(text) > 32768:
        raise ValueError("Cookie 过长（上限 32KB）。")
    if any(ord(char) < 32 for char in text):
        raise ValueError("Cookie 包含控制字符，请粘贴单行 Cookie 请求头。")
    return text


class JobManager:
    """A single-worker job queue for the local browser GUI."""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.jobs: dict[str, dict[str, Any]] = {}
        self.order: list[str] = []
        self.queue: queue.Queue[str | None] = queue.Queue()
        self.worker = threading.Thread(target=self._worker, daemon=True, name="video-text-gui-worker")
        self.worker.start()

    def start(self, raw: Any) -> dict[str, Any]:
        if not isinstance(raw, dict):
            raise ValueError("请求参数必须是对象。")
        url, language = _validate_url_and_language(raw.get("url"), raw.get("language"))
        cookie = _normalize_cookie(raw.get("cookie"))
        with self.lock:
            active = sum(1 for j in self.jobs.values() if j["state"] in ("queued", "running"))
            if active >= 20:
                raise ValueError("排队任务太多了，请等已有任务结束。")
            job: dict[str, Any] = {
                "id": uuid.uuid4().hex,
                "state": "queued",
                "stage": "排队中",
                "progress": 0.0,
                "message": "已加入队列，等待执行…",
                "url": url,
                "language": language,
                "logs": [],
                "createdAt": _now_ms(),
                "startedAt": None,
                "finishedAt": None,
                "result": None,
                "error": None,
                "outputDir": None,
                "artifacts": {},
                "manifestData": None,
                "cookie": cookie,
                "proc": None,
                "cancelRequested": False,
            }
            self.jobs[job["id"]] = job
            self.order.append(job["id"])
            self._prune()
            self.queue.put(job["id"])
            return _snapshot(job)

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self.lock:
            job = self.jobs.get(job_id)
            return _snapshot(job) if job else None

    def list(self) -> list[dict[str, Any]]:
        with self.lock:
            jobs = [self.jobs[i] for i in self.order if i in self.jobs]
            jobs.sort(key=lambda j: j["createdAt"], reverse=True)
            return [_snapshot(j, include_logs=False) for j in jobs[:24]]

    def cancel(self, job_id: str) -> dict[str, Any] | None:
        proc = None
        with self.lock:
            job = self.jobs.get(job_id)
            if not job:
                return None
            if job["state"] == "queued":
                job["state"] = "cancelled"
                job["stage"] = "已取消"
                job["message"] = "任务已取消。"
                job["error"] = "cancelled"
                job["finishedAt"] = _now_ms()
                job["cookie"] = None
            elif job["state"] == "running" and not job["cancelRequested"]:
                job["cancelRequested"] = True
                job["message"] = "正在取消…"
                proc = job.get("proc")
            snapshot = _snapshot(job)
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass
        return snapshot

    def save(self, job_id: str) -> dict[str, Any] | None:
        """Persist the in-memory transcript pack only when the user asks to."""
        with self.lock:
            job = self.jobs.get(job_id)
            if not job:
                return None
            if job["state"] != "done" or not job.get("result"):
                raise RuntimeError("任务尚未完成。")
            if job["result"].get("saved"):
                return _snapshot(job)
            artifacts = job.get("artifacts") or {}
            if any(name not in artifacts for name in ARTIFACT_NAMES):
                raise RuntimeError("没有可保存的文字稿。")
            manifest = job.get("manifestData") or {}
            source = manifest.get("source") or {}
            out = _next_empty_dir(ROOT / "outputs" / _safe_id(source.get("id") or job["id"]))
            try:
                for name in ARTIFACT_NAMES:
                    (out / name).write_text(artifacts[name], encoding="utf-8", newline="\n")
            except Exception:
                shutil.rmtree(out, ignore_errors=True)
                raise
            job["outputDir"] = str(out.resolve())
            job["result"]["saved"] = True
            job["result"]["outputDir"] = job["outputDir"]
            return _snapshot(job)

    def _prune(self) -> None:
        while len(self.order) > 50:
            found = next((i for i in self.order if self.jobs.get(i, {}).get("state") not in ("queued", "running")), None)
            if not found:
                break
            self.order.remove(found)
            self.jobs.pop(found, None)

    def _worker(self) -> None:
        while True:
            job_id = self.queue.get()
            if job_id is None:
                return
            with self.lock:
                job = self.jobs.get(job_id)
                if not job or job["state"] != "queued":
                    continue
            self._run(job)

    def _run(self, job: dict[str, Any]) -> None:
        with self.lock:
            job["state"] = "running"
            job["startedAt"] = _now_ms()
            job["stage"] = "启动中"
            job["message"] = "正在启动本地转写器…"
        lines: list[str] = []
        proc = None
        stage_root: Path | None = None
        try:
            # The CLI writes a tiny text pack into an isolated temporary folder.
            # We immediately read it into memory and delete that folder; nothing
            # is written to outputs/ unless the user later presses “生成文字稿”.
            stage_root = Path(tempfile.mkdtemp(prefix="gui_job_", dir=str(config.WORK_DIR)))
            stage_out = stage_root / "pack"
            env = dict(os.environ)
            env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"})
            if job.get("cookie"):
                env["BILI_AI_COOKIE"] = job["cookie"]
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            proc = subprocess.Popen(
                [sys.executable, str(EXTRACT_SCRIPT), job["url"], "--language", job["language"], "--out", str(stage_out)],
                cwd=str(ROOT),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creationflags,
            )
            with self.lock:
                job["proc"] = proc
                if job["cancelRequested"]:
                    proc.terminate()
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                lines.append(raw_line)
                if len(lines) > 3000:
                    del lines[:1000]
                with self.lock:
                    _interpret_line(job, raw_line)
            code = proc.wait()
            with self.lock:
                cancelled = bool(job["cancelRequested"])
                job["proc"] = None
            if cancelled:
                self._finish_cancelled(job)
                return
            if code != 0:
                detail = "".join(lines[-20:]).strip() or f"退出码 {code}"
                raise RuntimeError(f"转写失败：{detail[-3000:]}")
            artifacts: dict[str, str] = {}
            try:
                for name in ARTIFACT_NAMES:
                    artifacts[name] = (stage_out / name).read_text(encoding="utf-8")
                manifest = json.loads(artifacts["manifest.json"])
            except Exception as exc:
                raise RuntimeError(f"转写完成，但无法读取临时文字稿：{exc}") from exc
            shutil.rmtree(stage_root, ignore_errors=True)
            stage_root = None
            with self.lock:
                job["artifacts"] = artifacts
                job["manifestData"] = manifest
                job["outputDir"] = None
                job["result"] = _summarize_manifest(manifest)
                job["state"] = "done"
                job["stage"] = "完成"
                job["progress"] = 100.0
                job["message"] = "转写完成（只显示在页面，尚未写入文件）"
                job["finishedAt"] = _now_ms()
        except Exception as exc:
            with self.lock:
                if job.get("cancelRequested") or job.get("state") == "cancelled":
                    self._finish_cancelled(job)
                else:
                    job["state"] = "error"
                    job["stage"] = "失败"
                    job["error"] = str(exc)[-3000:]
                    job["message"] = str(exc).splitlines()[0][:500]
                    job["finishedAt"] = _now_ms()
                job["proc"] = None
        finally:
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                except Exception:
                    pass
            if stage_root is not None:
                shutil.rmtree(stage_root, ignore_errors=True)
            with self.lock:
                job["cookie"] = None
    def _finish_cancelled(self, job: dict[str, Any]) -> None:
        with self.lock:
            job["state"] = "cancelled"
            job["stage"] = "已取消"
            job["message"] = "任务已取消。"
            job["error"] = "cancelled"
            job["finishedAt"] = _now_ms()

    def shutdown(self) -> None:
        with self.lock:
            for job in self.jobs.values():
                if job["state"] == "running" and job.get("proc") is not None:
                    try:
                        job["proc"].terminate()
                    except Exception:
                        pass
                elif job["state"] == "queued":
                    job["state"] = "cancelled"
                    job["message"] = "服务已停止。"
        self.queue.put(None)


class Handler(BaseHTTPRequestHandler):
    server_version = "VideoToTextWebGUI/" + __version__
    manager: JobManager

    def log_message(self, fmt: str, *args: Any) -> None:
        # Keep the console quiet unless explicitly debugging.
        if os.environ.get("VIDEOPACK_WEBGUI_DEBUG") == "1":
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _send(self, status: int, body: bytes, content_type: str, extra_headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'")
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, data: Any) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _error(self, status: int, message: str) -> None:
        self._json(status, {"error": message})

    def _same_origin_allowed(self) -> bool:
        fetch_site = (self.headers.get("Sec-Fetch-Site") or "").lower()
        if fetch_site in ("cross-site", "same-site"):
            return False
        origin = self.headers.get("Origin")
        if not origin:
            return True
        host = self.headers.get("Host") or ""
        return origin.rstrip("/") == f"http://{host}"

    def _read_json(self) -> Any:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ValueError("请求体长度无效。")
        if length > MAX_BODY_BYTES:
            raise ValueError("请求体过大（上限 64KB）。")
        raw = self.rfile.read(length) if length else b"{}"
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception as exc:
            raise ValueError("请求体不是有效的 JSON。") from exc

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            if path in ("/", "/index.html"):
                self._send_file(WEBUI_DIR / "index.html", "text/html; charset=utf-8")
                return
            if path == "/styles.css":
                self._send_file(WEBUI_DIR / "styles.css", "text/css; charset=utf-8")
                return
            if path == "/app.js":
                self._send_file(WEBUI_DIR / "app.js", "text/javascript; charset=utf-8")
                return
            if path in ("/icon.svg", "/favicon.ico"):
                self._send_file(WEBUI_DIR / "icon.svg", "image/svg+xml")
                return
            if path == "/api/health":
                self._json(200, {"ok": True, "version": __version__, "name": "video-to-text-webgui"})
                return
            if path == "/api/jobs":
                self._json(200, {"jobs": self.manager.list()})
                return
            match = re.match(r"^/api/jobs/([A-Za-z0-9_-]+)(?:/(cancel|file|reveal|save))?$", path)
            if not match:
                self._error(404, "未找到页面或接口。")
                return
            job_id, action = match.group(1), match.group(2) or ""
            if self.command == "GET" and action == "":
                snapshot = self.manager.get(job_id)
                if snapshot is None:
                    self._error(404, "找不到这个任务（可能已过期或服务已重启）。")
                else:
                    self._json(200, snapshot)
                return
            if self.command == "GET" and action == "file":
                self._serve_artifact(job_id, parse_qs(parsed.query).get("path", [""])[0], parse_qs(parsed.query).get("download", [""])[0] == "1")
                return
            self._error(405 if action in ("cancel", "reveal", "save") and self.command == "GET" else 404, "不支持的请求。")
        except Exception as exc:
            self._error(500, f"内部错误：{exc}")

    def do_POST(self) -> None:  # noqa: N802
        if not self._same_origin_allowed():
            self._error(403, "只允许本页面发起的请求。")
            return
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            if path == "/api/jobs":
                try:
                    job = self.manager.start(self._read_json())
                except ValueError as exc:
                    self._error(400, str(exc))
                    return
                self._json(202, job)
                return
            match = re.match(r"^/api/jobs/([A-Za-z0-9_-]+)/(cancel|reveal|save)$", path)
            if not match:
                self._error(404, "未找到接口。")
                return
            job_id, action = match.group(1), match.group(2)
            if action == "cancel":
                snapshot = self.manager.cancel(job_id)
                if snapshot is None:
                    self._error(404, "找不到这个任务。")
                else:
                    self._json(200, snapshot)
                return
            if action == "save":
                try:
                    snapshot = self.manager.save(job_id)
                except RuntimeError as exc:
                    self._error(409, str(exc))
                    return
                if snapshot is None:
                    self._error(404, "找不到这个任务。")
                else:
                    self._json(200, snapshot)
                return
            if action == "reveal":
                snapshot = self.manager.get(job_id)
                if snapshot is None:
                    self._error(404, "找不到这个任务。")
                    return
                if snapshot["state"] != "done":
                    self._error(409, "任务尚未完成。")
                    return
                if not (snapshot.get("result") or {}).get("saved") or not snapshot.get("outputDir"):
                    self._error(409, "文字稿文件还没有生成，请先点击“生成文字稿”。")
                    return
                directory = Path(snapshot["outputDir"])
                if not directory.exists():
                    self._error(404, "输出目录不存在。")
                    return
                if os.name == "nt":
                    os.startfile(str(directory))  # type: ignore[attr-defined]
                elif sys.platform == "darwin":
                    subprocess.Popen(["open", str(directory)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    subprocess.Popen(["xdg-open", str(directory)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self._json(200, {"ok": True})
                return
            self._error(404, "未找到接口。")
        except Exception as exc:
            self._error(500, f"内部错误：{exc}")

    def _send_file(self, path: Path, content_type: str) -> None:
        try:
            data = path.read_bytes()
        except OSError:
            self._error(404, "静态文件不存在。")
            return
        self._send(200, data, content_type)

    def _serve_artifact(self, job_id: str, requested: str, download: bool) -> None:
        with self.manager.lock:
            job = self.manager.jobs.get(job_id)
            if not job:
                self._error(404, "找不到这个任务。")
                return
            state = job["state"]
            artifacts = dict(job.get("artifacts") or {})
        if state != "done":
            self._error(409, "任务尚未完成。")
            return
        relative = requested.replace("\\", "/")
        if not relative or "\x00" in relative or relative.startswith("/") or Path(relative).is_absolute():
            self._error(400, "缺少或非法的文件路径。")
            return
        normalized = Path(relative)
        if any(part == ".." for part in normalized.parts) or normalized.suffix.lower() not in ARTIFACT_EXTENSIONS:
            self._error(403, "该文件不允许在页面中预览。")
            return
        name = normalized.as_posix()
        if name not in ARTIFACT_NAMES or name not in artifacts:
            self._error(404, "找不到请求的文件。")
            return
        data = artifacts[name].encode("utf-8")
        if len(data) > MAX_ARTIFACT_BYTES:
            self._error(413, "文件过大，无法在页面内预览。")
            return
        content_types = {
            ".txt": "text/plain; charset=utf-8",
            ".srt": "text/plain; charset=utf-8",
            ".vtt": "text/vtt; charset=utf-8",
            ".json": "application/json; charset=utf-8",
        }
        headers = {}
        if download:
            headers["Content-Disposition"] = f'attachment; filename="{name}"'
        self._send(200, data, content_types.get(normalized.suffix.lower(), "application/octet-stream"), headers)


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    # SO_REUSEADDR on Windows lets a second process bind the same port. Keep
    # the single-instance contract strict here; POSIX may still reuse TIME_WAIT.
    allow_reuse_address = os.name != "nt"


def make_server(port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    manager = JobManager()
    handler = type("VideoTextHandler", (Handler,), {"manager": manager})
    server = LocalServer(("127.0.0.1", port), handler)
    server.jobs = manager  # type: ignore[attr-defined]
    return server


def _is_running(port: int) -> bool:
    try:
        with urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1.0) as response:
            info = json.loads(response.read().decode("utf-8"))
        return info.get("name") == "video-to-text-webgui"
    except Exception:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="本地浏览器 GUI：输入视频链接，在网页中查看文字稿。")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"仅监听 127.0.0.1 的端口（默认 {DEFAULT_PORT}）")
    parser.add_argument("--open", dest="open_browser", action="store_true", help="启动后在默认浏览器打开页面")
    args = parser.parse_args(argv)
    if args.port > 0 and _is_running(args.port):
        url = f"http://127.0.0.1:{args.port}/"
        print(f"视频转文字网页已经在运行：{url}", flush=True)
        if args.open_browser:
            webbrowser.open(url)
        return 0
    try:
        server = make_server(args.port)
    except OSError as exc:
        url = f"http://127.0.0.1:{args.port}/"
        try:
            if _is_running(args.port):
                print(f"视频转文字网页已经在运行：{url}", flush=True)
                if args.open_browser:
                    webbrowser.open(url)
                return 0
        except Exception:
            pass
        print(f"无法监听 127.0.0.1:{args.port}：{exc}", file=sys.stderr)
        print("可以关闭占用该端口的程序，或运行：python backend\\videopack\\webgui.py --port 8791 --open", file=sys.stderr)
        return 1
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    print("=" * 64)
    print(f"视频转文字 · 本地网页 v{__version__}")
    print(f"在浏览器打开：{url}")
    print("按 Ctrl+C 停止。页面使用本机 127.0.0.1，不会对外网开放。")
    print("=" * 64, flush=True)
    if args.open_browser:
        threading.Timer(0.35, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在停止…")
    finally:
        try:
            server.jobs.shutdown()  # type: ignore[attr-defined]
        except Exception:
            pass
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
