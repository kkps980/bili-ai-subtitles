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
| yt-dlp | 2026.10.26 | Unlicense | https://github.com/yt-dlp/yt-dlp |

Transitive dependencies (for example `httpx2`, `hf-xet`, `protobuf`, `flatbuffers`,
`pyyaml`, `click`, `filelock`, `fsspec`, `tqdm`, `colorama`, `packaging`,
`annotated-types`, `typing-extensions`, `anyio`, `h11`) remain under their own
respective licenses in the distribution metadata.

## Video content extractor dependencies

Installed by `scripts/setup-extractor.ps1` / `requirements-extract.txt` (optional for users who only run the subtitle extension):

| Package | Version used | License | Project |
| --- | --- | --- | --- |
| rapidocr-onnxruntime | 1.4.4 | Apache-2.0 | https://github.com/RapidAI/RapidOCR |
| OpenCV Python (`opencv-python`) | 5.1.0.95 | Apache-2.0 | https://github.com/opencv/opencv-python |
| Pillow | 13.0.0 | MIT-CMU | https://github.com/python-pillow/Pillow |
| Shapely | 2.2.0 | BSD-3-Clause | https://github.com/shapely/shapely |
| pyclipper | 1.4.0 | MIT | https://github.com/fonttools/pyclipper |
| six | 1.17.0 | MIT | https://github.com/benjaminp/six |

RapidOCR's Python wheel bundles its own ONNX OCR models. `PyAV`, NumPy,
onnxruntime and yt-dlp used by the extractor are already listed in the runtime
table above.

## Speech model

- **Systran/faster-whisper-small** — the model card declares MIT
  (<https://huggingface.co/Systran/faster-whisper-small>). It is a converted
  Whisper-small model derived from OpenAI Whisper (MIT). Model weights are not
  stored in this repository; `scripts/setup-model.ps1` downloads the four files
  from the `hf-mirror.com` mirror and verifies SHA-256 hashes.

## Development-only dependencies

| Package | Version used | License | Project |
| --- | --- | --- | --- |
| Playwright (Python) | 1.66.0 | Apache-2.0 | https://github.com/microsoft/playwright-python |
| Chromium test browser | Playwright build 1259 (Chrome for Testing 160) | BSD-style and other open-source licenses | https://chromium.googlesource.com/chromium/src/ |

Playwright and Chromium are only installed for the optional browser tests and
are not part of the runtime requirement.
