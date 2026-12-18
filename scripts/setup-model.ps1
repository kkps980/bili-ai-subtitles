# Download the pinned faster-whisper small model directly from hf-mirror.
# The huggingface_hub metadata API can be rate-limited (HTTP 429); direct file
# downloads are reliable and resume with curl -C -. Every file is verified by
# size and SHA-256 after download.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$dir = Join-Path $root 'backend\data\models\faster-whisper-small'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$base = 'https://hf-mirror.com/Systran/faster-whisper-small/resolve/main'
$files = [ordered]@{
    'config.json'    = @{ Size = 2370;      Sha256 = 'b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828' }
    'tokenizer.json' = @{ Size = 2203239;   Sha256 = 'fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab' }
    'vocabulary.txt' = @{ Size = 459861;    Sha256 = '34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913' }
    'model.bin'      = @{ Size = 483546902; Sha256 = '3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671' }
}
foreach ($name in $files.Keys) {
    $out = Join-Path $dir $name
    $expected = $files[$name]
    $ok = $false
    if (Test-Path -LiteralPath $out) {
        $existingLength = (Get-Item -LiteralPath $out).Length
        if ($existingLength -eq $expected.Size) {
            $existingHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $out).Hash.ToLowerInvariant()
            $ok = ($existingHash -eq $expected.Sha256)
        }
    }
    if ($ok) {
        Write-Host "Already downloaded and verified: $name"
        continue
    }
    Write-Host "Downloading $name ($($expected.Size) bytes)..."
    if (Get-Command curl.exe -ErrorAction SilentlyContinue) {
        & curl.exe -L --fail --show-error --retry 5 --retry-all-errors --retry-delay 3 -C - -o $out "$base/$name"
        if ($LASTEXITCODE -ne 0) { throw "curl failed for $name (exit $LASTEXITCODE)" }
    } else {
        Invoke-WebRequest -Uri "$base/$name" -OutFile $out -UseBasicParsing
    }
    $actualLength = (Get-Item -LiteralPath $out).Length
    if ($actualLength -ne $expected.Size) { throw "Size mismatch for $name`: expected $($expected.Size), got $actualLength" }
    $actualHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $out).Hash.ToLowerInvariant()
    if ($actualHash -ne $expected.Sha256) { throw "SHA-256 mismatch for $name`: expected $($expected.Sha256), got $actualHash" }
    Write-Host "Verified: $name"
}
Write-Host 'All model files are ready.'
