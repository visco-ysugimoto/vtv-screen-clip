@echo off
cd /d "%~dp0"
if exist "%~dp0VtvImageClip.exe" (
    start "" "%~dp0VtvImageClip.exe"
    exit /b 0
)
where pythonw >nul 2>&1
if not errorlevel 1 (
    start "" pythonw "%~dp0clip_image.py"
    exit /b 0
)
where python >nul 2>&1
if errorlevel 1 (
    echo Python が見つかりません。
    pause
    exit /b 1
)
start "" python "%~dp0clip_image.py"