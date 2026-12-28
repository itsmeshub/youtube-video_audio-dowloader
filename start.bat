@echo off
setlocal
cd /d "%~dp0"
for %%i in (python node npm.cmd ffmpeg ffprobe) do where %%i >nul 2>&1 || goto setup
if not exist dist\index.html goto setup
if not exist .venv\Scripts\python.exe goto setup
.venv\Scripts\python -c "import uvicorn,fastapi,yt_dlp,server" || goto setup
goto launch
:setup
call setup.bat || goto fail
:launch
call .venv\Scripts\activate.bat || goto fail
python launch.py || goto fail
exit /b 0
:fail
echo Check README.md for setup instructions.
pause
