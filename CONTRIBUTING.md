# Contributing

Thanks for considering a contribution!

## Ground rules

- This project is for personal, local subtitle generation. Do not add features
  that bypass DRM, login or access controls, or that bulk-download or
  redistribute videos/audio.
- Do not commit third-party media, cached subtitles, screenshots of copyrighted
  video content, model weights, or local test profiles.
- Be respectful in issues and pull requests.

## Development setup

```powershell
git clone <your fork url>
cd bili-ai-subtitles
powershell -ExecutionPolicy Bypass -File scripts\setup-backend.ps1
```

Run the offline tests from the repository root:

```powershell
backend\.venv\Scripts\python.exe -m unittest discover -s backend\tests -q
node --check extension/background.js
node --check extension/content.js
node --check extension/popup.js
node --check extension/options.js
```

For the optional live security test, start the backend first. It will otherwise
be skipped. For browser end-to-end testing install `requirements-dev.txt` and
Chromium for Playwright as shown in the README; those tests use real Bilibili
pages and may fail if the site changes or the network is unavailable.

## Pull requests

- Keep changes focused. Explain the user problem and what changed.
- Update the README/CHANGELOG when behaviour, setup, or permissions change.
- If you change permissions in `manifest.json`, explain why they are necessary.
- If you touch the HTTP API, keep it loopback-only and preserve the Origin
  guard or propose a stronger protection.
- Report what you tested and on which OS/browser.
- By contributing, you agree that your contribution is licensed under the
  project's MIT License.
