@echo off
cd /d "%~dp0"
where python >nul 2>&1
if errorlevel 1 (
    echo Python が見つかりません。
    pause
    exit /b 1
)
rem 開発用: 従来どおり黒い窓でコンソール常駐（--console）
python "%~dp0clip_image.py" --console %*
if errorlevel 1 pause