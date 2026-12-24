# 配布用フォルダ release\vtv-image-clip を作る。
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

python -m pip install -r requirements.txt
python -m PyInstaller --noconfirm --clean --onefile --windowed --name VtvImageClip --hidden-import PySide6.QtCore --hidden-import PySide6.QtGui --hidden-import PySide6.QtWidgets clip_image.py

$out = Join-Path $PSScriptRoot "release\vtv-image-clip"
if (Test-Path $out) {
    Remove-Item -Recurse -Force $out
}
New-Item -ItemType Directory -Path $out | Out-Null
Copy-Item "dist\VtvImageClip.exe" $out
Copy-Item "README.md" $out
Copy-Item "hotkey.txt" $out
$launcher = Get-ChildItem -File -Filter *.bat | Where-Object { $_.Name -ne "start_hotkey.bat" } | Select-Object -First 1
if (-not $launcher) {
    throw "launcher bat was not found"
}
Copy-Item $launcher.FullName $out

$zip = Join-Path $PSScriptRoot "release\vtv-image-clip.zip"
if (Test-Path $zip) {
    Remove-Item -Force $zip
}
Compress-Archive -Path $out -DestinationPath $zip
Write-Output "created $out"
Write-Output "created $zip"