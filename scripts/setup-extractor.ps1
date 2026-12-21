# Optional one-time setup for the video content extractor (keyframes + OCR).
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$venvPython = Join-Path $root 'backend\.venv\Scripts\python.exe'

if (-not (Test-Path -LiteralPath $venvPython)) {
    throw 'Backend environment is missing. Run scripts\setup-backend.ps1 first.'
}

Write-Host 'Installing extractor dependencies (RapidOCR and OpenCV)...'
& $venvPython -m pip install --disable-pip-version-check -r (Join-Path $root 'requirements-extract.txt')
if ($LASTEXITCODE -ne 0) { throw 'pip install failed' }

Write-Host ''
Write-Host 'Extractor environment is ready. Double-click extract-video.bat or run extract_video.py.'
