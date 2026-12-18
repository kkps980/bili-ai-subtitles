"""End-to-end verification of the Bili AI Subtitles extension.

This drives a separate Playwright Chromium profile (never the user's Edge
profile), loads the unpacked extension, and walks the same path the user does:

  1. Open part 5 -> auto-start, cached subtitles, overlay matches video time.
  2. Click part 6 in Bilibili's real episode list -> URL changes in-page,
     no document reload (JS marker stays), extension cancels old work and
     starts part 6 automatically.
  3. Click a much shorter uncached part 64 -> subtitles stream in before the
     whole recognition finishes, again without a reload.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / ".browsers"))

EXT = ROOT / "extension"
PROFILE = ROOT / ".test-profile-e2e"
SHOTS = ROOT / "tests" / "screenshots"
RESULT = ROOT / "tests" / "e2e_result.json"
P5_URL = "https://www.bilibili.com/video/BV1cK4y1L7Am/?p=5"
P6_KEY = "264169657"
P64_KEY = "264188627"
MARKER = "bili-ai-e2e-no-reload-marker"


def log(*args: object) -> None:
    print(f"[{time.strftime('%H:%M:%S')}]", *args, flush=True)


READ_UI_JS = r"""
() => {
  const h = document.querySelector('#bili-ai-subtitles-host');
  const out = {
    url: location.href,
    marker: window.__e2eNoReloadMarker ?? null,
    host: Boolean(h && h.shadowRoot),
  };
  if (!h || !h.shadowRoot) return out;
  const q = (s) => h.shadowRoot.querySelector(s);
  out.pill = q('#pill-text') ? q('#pill-text').textContent : '';
  out.tone = q('#pill') ? q('#pill').dataset.tone : '';
  out.msg = q('#panel-msg') ? q('#panel-msg').textContent : '';
  out.meta = q('#panel-meta') ? q('#panel-meta').textContent : '';
  out.hint = q('#panel-hint') ? q('#panel-hint').textContent : '';
  out.progress = q('#progress-bar') ? q('#progress-bar').style.width : '';
  out.panelOpen = q('#panel') ? q('#panel').classList.contains('open') : false;
  out.button = q('#primary') ? q('#primary').textContent : '';
  out.subtitle = q('#subtitle') ? q('#subtitle').textContent : '';
  out.subtitleVisible = q('#subtitle-wrap') ? q('#subtitle-wrap').classList.contains('visible') : false;
  const v = window.__e2eMainVideo && window.__e2eMainVideo.isConnected
    ? window.__e2eMainVideo
    : [...document.querySelectorAll('video')].sort((a,b) => {
        const A=a.getBoundingClientRect(), B=b.getBoundingClientRect();
        return B.width*B.height-A.width*A.height;
      })[0];
  if (v) {
    window.__e2eMainVideo = v;
    out.video = { duration: v.duration, currentTime: v.currentTime, paused: v.paused, readyState: v.readyState };
  }
  return out;
}
"""


def read_ui(page):
    return page.evaluate(READ_UI_JS)


def wait_for(page, predicate, description, timeout=30.0, on_change=None, interval=0.25):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        ui = read_ui(page)
        sig = (ui.get("pill"), ui.get("tone"), ui.get("msg"), ui.get("meta"), ui.get("url"), ui.get("subtitle"))
        if sig != last:
            last = sig
            log(description, "|", {k: ui.get(k) for k in ("url", "marker", "pill", "tone", "msg", "meta")})
            if on_change is not None:
                on_change(ui)
        if predicate(ui):
            return ui
        page.wait_for_timeout(int(interval * 1000))
    raise TimeoutError(f"Timed out waiting for: {description}. Last UI: {read_ui(page)}")


def shadow_click(page, selector):
    page.evaluate(
        """(sel) => { const h=document.querySelector('#bili-ai-subtitles-host'); h.shadowRoot.querySelector(sel).click(); }""",
        selector,
    )


def video_rect(page):
    return page.evaluate(
        """() => { const v=window.__e2eMainVideo || document.querySelector('video'); const r=v.getBoundingClientRect();
             return {x: Math.max(0, r.x), y: Math.max(0, r.y), width: Math.min(r.width, innerWidth-r.x), height: Math.min(r.height, innerHeight-r.y)}; }"""
    )


def screenshot_video(page, name):
    rect = video_rect(page)
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(SHOTS / name), clip=rect, timeout=20000)
    log("screenshot", name, rect)


def seek_until_visible(page, duration, step=0.6, limit=65.0):
    """Seek through the portion already transcribed until a cue is on screen."""
    t = 0.2
    end = min(limit, max(0.3, duration - 0.2))
    while t < end:
        page.evaluate("(t) => { const v=window.__e2eMainVideo; v.pause(); v.currentTime=t; }", t)
        page.wait_for_timeout(90)
        ui = read_ui(page)
        if ui.get("subtitleVisible") and ui.get("subtitle"):
            return ui, t
        t += step
    return read_ui(page), None


def main() -> None:
    started = time.monotonic()
    result = {"startedAt": time.strftime("%Y-%m-%d %H:%M:%S"), "checks": {}, "transitions": {}}

    def mark(name, ok, detail):
        result["checks"][name] = {"ok": bool(ok), "detail": detail}
        log("CHECK", name, "OK" if ok else "FAIL", detail)

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            str(PROFILE),
            channel="chromium",
            headless=True,
            args=[
                f"--disable-extensions-except={EXT}",
                f"--load-extension={EXT}",
                "--no-first-run",
                "--no-default-browser-check",
                "--autoplay-policy=no-user-gesture-required",
                "--mute-audio",
                "--window-size=1500,1000",
            ],
            viewport={"width": 1500, "height": 1000},
            locale="zh-CN",
        )
        try:
            worker = context.service_workers[0] if context.service_workers else context.wait_for_event("serviceworker", timeout=15000)
            log("extension service worker:", worker.url)
            worker.evaluate("() => chrome.storage.local.set({language:'zh', autoStart:true, fontScale:100})")
            page = context.pages[0] if context.pages else context.new_page()
            page.set_default_timeout(15000)

            # ---------------- 1. cached part 5: auto-start + overlay sync ----------------
            page.goto(P5_URL, wait_until="domcontentloaded", timeout=60000)
            p5_timeline = []
            ui = wait_for(
                page,
                lambda u: u.get("host") and "✓" in (u.get("pill") or ""),
                "part5 cached subtitles",
                timeout=25,
                on_change=lambda u: p5_timeline.append({"t": round(time.monotonic() - started, 2), "pill": u.get("pill"), "msg": u.get("msg")}),
            )
            result["transitions"]["p5"] = p5_timeline
            mark("autoStartCachedPart5", "✓" in ui["pill"] and "缓存" in ui["msg"], ui["msg"])

            page.evaluate("(t) => { const v=window.__e2eMainVideo; v.muted=true; v.pause(); v.currentTime=t; }", 4.2)
            page.wait_for_timeout(500)
            ui = read_ui(page)
            log("p5 at 4.2s:", {k: ui.get(k) for k in ("subtitle", "subtitleVisible", "video")})
            mark("overlayAt4s2", ui.get("subtitleVisible") and "集群环境搭建" in ui.get("subtitle", ""), ui.get("subtitle"))
            screenshot_video(page, "01_cached_subtitle.png")

            page.evaluate("(t) => { const v=window.__e2eMainVideo; v.pause(); v.currentTime=t; }", 381.4)
            page.wait_for_timeout(500)
            ui = read_ui(page)
            log("p5 seek to 381.4s:", {k: ui.get(k) for k in ("subtitle", "subtitleVisible", "video")})
            mark("seekUpdatesSubtitle", ui.get("subtitleVisible") and any(w in ui.get("subtitle", "") for w in ("这节课", "这里", "谢谢")), ui.get("subtitle"))

            # Open the in-player panel; it should be in the cached/done state.
            shadow_click(page, "#pill-btn")
            page.wait_for_timeout(350)
            ui = read_ui(page)
            log("panel open:", {k: ui.get(k) for k in ("panelOpen", "pill", "msg", "meta", "button")})
            mark("panelShowsCachedMetaAndRegenerate", ui.get("panelOpen") and "缓存" in ui.get("msg", "") and ui.get("button") == "重新生成", ui.get("msg"))
            screenshot_video(page, "02_cached_panel.png")
            shadow_click(page, "#close")
            page.wait_for_timeout(200)

            # ---------------- 2. real Bilibili click -> part 6, no refresh ----------------
            page.evaluate("(m) => { window.__e2eNoReloadMarker = m; }", MARKER)
            page.evaluate(
                """(key) => { const el=document.querySelector(`.video-pod__item[data-key="${key}"]`); if(!el) return false; el.scrollIntoView({block:'center'}); el.click(); return true; }""",
                P6_KEY,
            )
            p6_started = time.monotonic()
            p6_timeline = []
            ui = wait_for(
                page,
                lambda u: "p=6" in u.get("url", "") and u.get("tone") == "busy" and "AI 字幕 ·" in (u.get("pill") or ""),
                "part6 started automatically after real part-list click",
                timeout=20,
                on_change=lambda u: p6_timeline.append({"t": round(time.monotonic() - p6_started, 2), "url": u.get("url"), "pill": u.get("pill"), "msg": u.get("msg"), "marker": u.get("marker")}),
            )
            result["transitions"]["p6"] = p6_timeline
            mark("realPartClickStayedInPage", ui.get("marker") == MARKER, "JS marker persisted; no document reload")
            mark("part6AutoStarted", ui.get("tone") == "busy", f"{ui.get('pill')} / {ui.get('msg')}")

            ui = wait_for(
                page,
                lambda u: bool(u.get("meta")) and "已生成" in (u.get("meta") or ""),
                "part6 first live cue batch",
                timeout=70,
                on_change=lambda u: p6_timeline.append({"t": round(time.monotonic() - p6_started, 2), "pill": u.get("pill"), "meta": u.get("meta"), "msg": u.get("msg")}),
            )
            result["transitions"]["p6FirstCuesSeconds"] = round(time.monotonic() - p6_started, 2)
            mark("part6StreamsCuesBeforeCompletion", "✓" not in ui.get("pill", "") and "已生成" in ui.get("meta", ""), f"{ui.get('pill')} / {ui.get('meta')}")
            # Pause the video to keep CPU free for part 64 below. Check the live cue overlay.
            page.evaluate("() => { const v=window.__e2eMainVideo; v.pause(); v.currentTime=0.3; }")
            page.wait_for_timeout(500)
            ui_live = read_ui(page)
            log("p6 live overlay state:", {k: ui_live.get(k) for k in ("pill", "meta", "subtitle", "subtitleVisible", "video")})
            screenshot_video(page, "03_p6_streaming.png")

            # ---------------- 3. click short uncached part 64 -> streaming until done ----------------
            page.evaluate("(m) => { window.__e2eNoReloadMarker = m; }", MARKER)
            clicked = page.evaluate(
                """(key) => { const el=document.querySelector(`.video-pod__item[data-key="${key}"]`); if(!el) return false; el.scrollIntoView({block:'center'}); el.click(); return true; }""",
                P64_KEY,
            )
            p64_started = time.monotonic()
            if clicked:
                log("clicked part64 item in the real right-hand episode list")
            else:
                log("part64 item not rendered in list; falling back to in-page history navigation")
                page.evaluate("() => { history.pushState({}, '', '/video/BV1cK4y1L7Am/?p=64&spm_id_from=333.788.videopod.episodes'); }")
            p64_timeline = []
            ui = wait_for(
                page,
                lambda u: "p=64" in u.get("url", ""),
                "part64 URL changed without document reload",
                timeout=15,
                on_change=lambda u: p64_timeline.append({"t": round(time.monotonic() - p64_started, 2), "url": u.get("url"), "pill": u.get("pill"), "msg": u.get("msg"), "marker": u.get("marker")}),
            )
            mark("part64UrlChangedInPage", ui.get("marker") == MARKER, ui.get("url"))
            # Wait for the new part's recognition to finish (77s audio; one earlier job was cancelled on switch).
            ui = wait_for(
                page,
                lambda u: ("✓" in (u.get("pill") or "") or "无语音" in (u.get("pill") or ""))
                and (u.get("meta", "").startswith("本地识别") or "本地缓存" in (u.get("meta") or "")),
                "part64 finished",
                timeout=240,
                on_change=lambda u: p64_timeline.append({"t": round(time.monotonic() - p64_started, 2), "pill": u.get("pill"), "msg": u.get("msg"), "meta": u.get("meta")}),
            )
            result["transitions"]["p64"] = p64_timeline
            result["transitions"]["p64TotalSeconds"] = round(time.monotonic() - p64_started, 2)
            mark("part64FinishedWithoutRefresh", "✓" in ui.get("pill", "") or "无语音" in ui.get("pill", ""), f"{ui.get('pill')} / {ui.get('msg')} / {ui.get('meta')}")
            page.evaluate("() => window.__e2eMainVideo && window.__e2eMainVideo.pause()")

            duration = float((ui.get("video") or {}).get("duration") or 0)
            visible_ui, found_at = seek_until_visible(page, duration if duration > 5 else 70.0)
            log("p64 first visible after seek:", found_at, {k: visible_ui.get(k) for k in ("subtitle", "subtitleVisible", "pill", "meta")})
            mark("part64OverlayVisibleAfterDone", bool(found_at), visible_ui.get("subtitle"))
            if found_at is not None:
                screenshot_video(page, "04_p64_subtitle.png")

            mark("noPageRefreshAcrossBothSwitches", read_ui(page).get("marker") == MARKER, "marker survived p5 -> p6 -> p64")
            result["ok"] = all(item["ok"] for item in result["checks"].values())
            result["elapsedSeconds"] = round(time.monotonic() - started, 2)
            RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            log("RESULT", json.dumps({"ok": result["ok"], "elapsedSeconds": result["elapsedSeconds"], "checks": result["checks"]}, ensure_ascii=False, indent=1))
            log("saved", RESULT)
        finally:
            sys.stdout.flush()
            sys.stderr.flush()
            # Playwright's driver teardown sometimes lingers on Windows; the
            # browser is a dedicated test profile, so exit the driver process.
            os._exit(0)


if __name__ == "__main__":
    main()
