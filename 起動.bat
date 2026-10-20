@echo off
cd /d "%~dp0"
if not exist "%~dp0VtvImageClip.exe" (
    echo VtvImageClip.exe が同じフォルダにありません。
    pause
    exit /b 1
)
"%~dp0VtvImageClip.exe" %*
if errorlevel 1 pause
