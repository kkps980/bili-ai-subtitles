# Third-party notices

This project is MIT-licensed (see [LICENSE](LICENSE)). It depends on the
following third-party software and model. Their own licenses continue to apply
to their respective code and files. License identifiers below reflect the
package metadata or model card at the time of release; always consult the
upstream project for the authoritative text.

## Runtime dependencies

| Package | Version used | License | Project |
| --- | --- | --- | --- |
| faster-whisper | 1.2.1 | MIT | https://github.com/SYSTRAN/faster-whisper |
| CTranslate2 | 4.9.3 | MIT | https://github.com/OpenNMT/CTranslate2 |
| PyAV (`av`) | 18.1.1 | BSD-3-Clause | https://github.com/PyAV-Org/PyAV |
| onnxruntime | 1.32.0 | MIT | https://github.com/microsoft/onnxruntime |
| Hugging Face Hub | 2.8.0 | Apache-2.0 | https://github.com/huggingface/huggingface_hub |
| tokenizers | 0.23.3 | Apache-2.0 | https://github.com/huggingface/tokenizers |
| NumPy | 2.4.6 | BSD-3-Clause (plus bundled third-party licenses) | https://numpy.org/ |
| FastAPI | 0.168.1 | MIT | https://github.com/fastapi/fastapi |
| Starlette | 1.10.0 | BSD-3-Clause | https://github.com/encode/starlette |
| Pydantic | 2.14.4 | MIT | https://github.com/pydantic/pydantic |
| Uvicorn | 0.58.0 | BSD-3-Clause | https://github.com/encode/uvicorn |
| yt-dlp | 2026.12.12 | Unlicense | https://github.com/yt-dlp/yt-dlp |
| Playwright (Python) | 1.66.0 | Apache-2.0 | https://github.com/microsoft/playwright-python |

Transitive dependencies (for example `httpx2`, `hf-xet`, `protobuf`, `flatbuffers`,
`pyyaml`, `click`, `filelock`, `fsspec`, `tqdm`, `colorama`, `packaging`,
`annotated-types`, `typing-extensions`, `anyio`, `h11`) remain under their own
respective licenses in the distribution metadata.

## Speech model

- **Systran/faster-whisper-small** — the model card declares MIT
  (<https://huggingface.co/Systran/faster-whisper-small>). It is a converted
  Whisper-small model derived from OpenAI Whisper (MIT). Model weights are not
  stored in this repository; `scripts/setup-model.ps1` downloads the four files
  from the `hf-mirror.com` mirror and verifies SHA-256 hashes.

## Optional browser test setup

| Package | Version used | License | Project |
| --- | --- | --- | --- |
| Chromium test browser | Playwright build 1259 (Chrome for Testing 160) | BSD-style and other open-source licenses | https://chromium.googlesource.com/chromium/src/ |

Playwright is also used at runtime for Douyin links: it drives the already
installed Microsoft Edge or Google Chrome to read the page's own video detail
response, so no Playwright browser download is required for that path. The
Chromium test browser above is only used by the optional extension tests.
