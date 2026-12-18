# Security policy

## Supported versions

Security fixes are applied to the latest released version (`0.1.x` at the time of writing).

## Reporting a vulnerability

Please do not open a public issue for a suspected vulnerability. Use GitHub's
private vulnerability reporting (the repository's **Security → Report a
vulnerability** page) with:

- a short description of the issue,
- steps to reproduce,
- affected version and environment,
- any suggested fix.

This is a small personal-use project maintained on a best-effort basis.

## Threat model and boundaries

- The backend is a **local personal service**. It binds to `127.0.0.1:8765` and
  is not intended for LAN, public, proxy, or multi-user deployment. Never bind
  it to `0.0.0.0` or forward the port.
- The API has no account authentication. Its browser Origin guard allows only
  extension origins (`chrome-extension://…`, `moz-extension://…`) and the local
  documentation origin, and rejects other website origins. This reduces the
  risk of a visited website silently triggering CPU-heavy jobs; it is **not** a
  replacement for authentication. Any local process that can reach localhost
  can call the API.
- The service only accepts normal `bilibili.com/video/…` URLs (BV or av, plus
  optional `?p=` part). Other URLs are rejected to avoid arbitrary downloader
  targets.
- No Bilibili cookies, accounts, API keys, or tokens are required or stored by
  this project. Audio and subtitles stay on the local machine. Temporary audio
  files are deleted after a job; completed subtitle text is cached under
  `backend/data/cache/`.
- Only install the extension from the source you built or reviewed. Loading an
  unpacked extension in developer mode grants it the permissions listed in
  `extension/manifest.json`: local storage plus access to `www.bilibili.com`
  and `127.0.0.1:8765` only.

## Before publishing a fork or release

Do not commit `backend/data/`, `.venv/`, `.browsers/`, test browser profiles,
logs, downloaded media, cached subtitles, or screenshots containing third-party
video content. Check `git status` and `git ls-files` before pushing.
