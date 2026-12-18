# One-time backend setup for a fresh checkout on Windows.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$venvPython = Join-Path $backend '.venv\Scripts\python.exe'

if (-not (Test-Path -LiteralPath $venvPython)) {
    Write-Host 'Creating Python virtual environment...'
    python -m venv (Join-Path $backend '.venv')
}
if (-not (Test-Path -LiteralPath $venvPython)) {
    throw "Python venv was not created. Install Python 3.11 x64 first."
}

Write-Host 'Installing Python packages...'
& $venvPython -m pip install --disable-pip-version-check -r (Join-Path $backend 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'pip install failed' }

& (Join-Path $PSScriptRoot 'setup-model.ps1')
Write-Host ''
Write-Host 'Backend setup done. Double-click start-backend.bat to start.'
