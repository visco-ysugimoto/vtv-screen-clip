@echo off
cd /d "%~dp0"
where python >nul 2>&1
if errorlevel 1 (
    echo Python が見つかりません。
    pause
    exit /b 1
)
rem この窓を開いたままにする。閉じるとショートカットは止まります。
python "%~dp0clip_image.py" %*
if errorlevel 1 pause
