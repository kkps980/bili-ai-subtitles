"""Smoke-test the extension popup and settings page against the live backend."""
from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / ".browsers"))
EXT = ROOT / "extension"
PROFILE = ROOT / ".test-profile-ui"
SHOTS = ROOT / "tests" / "screenshots"


def main() -> None:
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            str(PROFILE), channel="chromium", headless=True,
            args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}", "--no-first-run", "--mute-audio"],
            viewport={"width": 1280, "height": 1000}, locale="zh-CN",
        )
        try:
            worker = context.service_workers[0] if context.service_workers else context.wait_for_event("serviceworker", timeout=15000)
            ext_id = worker.url.split("/")[2]
            worker.evaluate("() => chrome.storage.local.set({language:'zh', autoStart:true, fontScale:100})")
            errors = []
            bili = context.pages[0] if context.pages else context.new_page()
            bili.goto("https://www.bilibili.com/video/BV1cK4y1L7Am/?p=5", wait_until="domcontentloaded", timeout=60000)
            bili.wait_for_selector("#bili-ai-subtitles-host", timeout=15000)
            bili.wait_for_timeout(1700)

            popup = context.new_page()
            popup.set_viewport_size({"width": 390, "height": 720})
            popup.on("pageerror", lambda err: errors.append(f"popup pageerror: {err}"))
            popup.goto(f"chrome-extension://{ext_id}/popup.html")
            popup.wait_for_function("() => document.querySelector('#serverText').textContent !== '正在检测…'", timeout=10000)
            print("POPUP (active tab is popup; page state expected to say open Bilibili):")
            print("  server:", popup.locator("#serverText").inner_text(), "|", popup.locator("#serverDetail").inner_text())
            print("  page:", popup.locator("#pageText").inner_text(), "|", popup.locator("#pageDetail").inner_text())
            print("  autoStart:", popup.locator("#autoStart").is_checked(), "lang:", popup.locator("#language").input_value())
            popup.screenshot(path=str(SHOTS / "05_popup.png"), full_page=True)

            # Make the Bilibili tab active, then re-run the popup's page-state reader
            # while the popup document is still alive. This is what the user sees
            # when opening the action popup from a Bilibili tab.
            bili_tab_id = worker.evaluate("""async () => {
                const tabs = await chrome.tabs.query({url:'https://www.bilibili.com/*'});
                if (!tabs.length) return null;
                await chrome.tabs.update(tabs[0].id, {active:true});
                return tabs[0].id;
            }""")
            print("  bilibili tab id made active:", bili_tab_id)
            result = popup.evaluate("async () => { await refreshPageState(); return {page: document.querySelector('#pageText').textContent, detail: document.querySelector('#pageDetail').textContent}; }")
            print("  popup after activating Bili tab:", result)
            if "就绪" not in result["page"]:
                print("WARN: popup did not show ready page status; detail above")
            popup.bring_to_front()
            popup.screenshot(path=str(SHOTS / "05_popup.png"), full_page=True)

            options = context.new_page()
            options.set_viewport_size({"width": 960, "height": 1200})
            options.on("pageerror", lambda err: errors.append(f"options pageerror: {err}"))
            options.goto(f"chrome-extension://{ext_id}/options.html")
            options.wait_for_function("() => document.querySelector('#serverText').textContent !== '正在检测…'", timeout=10000)
            print("OPTIONS server:", options.locator("#serverText").inner_text(), "|", options.locator("#serverDetail").inner_text())
            options.screenshot(path=str(SHOTS / "06_options.png"), full_page=True)
            print("page errors:", errors)
            print("UI smoke test finished")
        except Exception:
            traceback.print_exc()
        finally:
            sys.stdout.flush()
            sys.stderr.flush()
            os._exit(0)


if __name__ == "__main__":
    main()
