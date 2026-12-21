# Create clickable shortcuts for the local Video-to-Text browser GUI.
# Double-clicking the shortcut runs pythonw.exe directly (no console window, no
# need to browse the repository). If the local service is already running, the
# same shortcut simply opens the page in the default browser.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$pythonw = Join-Path $root 'backend\.venv\Scripts\pythonw.exe'
$webgui = Join-Path $root 'backend\videopack\webgui.py'
$icon = Join-Path $root 'backend\videopack\webui\video-to-text.ico'

if (-not (Test-Path -LiteralPath $pythonw)) {
    throw 'Backend environment is missing. Run scripts\setup-backend.ps1 first.'
}
if (-not (Test-Path -LiteralPath $webgui)) {
    throw 'The browser GUI server is missing: backend\videopack\webgui.py'
}

$wsh = New-Object -ComObject WScript.Shell
$targets = @(
    [Environment]::GetFolderPath('Desktop'),
    [Environment]::GetFolderPath('Programs')
)

foreach ($dir in $targets) {
    if (-not $dir -or -not (Test-Path -LiteralPath $dir)) { continue }
    $path = Join-Path $dir '视频转文字.lnk'
    $shortcut = $wsh.CreateShortcut($path)
    $shortcut.TargetPath = $pythonw
    $shortcut.Arguments = '"' + $webgui + '" --port 8790 --open'
    $shortcut.WorkingDirectory = $root
    $shortcut.Description = '本地视频转文字页面（在浏览器中显示文字稿）'
    if (Test-Path -LiteralPath $icon) { $shortcut.IconLocation = "$icon,0" }
    $shortcut.WindowStyle = 7
    $shortcut.Save()
    Write-Host "Created shortcut: $path"
}
Write-Host ''
Write-Host 'Done. Double-click the “视频转文字” icon on the Desktop or in the Start Menu.'
