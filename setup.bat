@echo off
setlocal
cd /d "%~dp0"
for %%i in (python node npm.cmd ffmpeg ffprobe) do (
 where %%i >nul 2>&1 || (echo Missing %%i - see README.md & exit /b 1)
)
python -c "import sys;assert sys.version_info >= (3,11)" || exit /b 1
if not exist .venv\Scripts\python.exe python -m venv .venv
call .venv\Scripts\activate.bat || exit /b 1
python -m pip install --upgrade pip || exit /b 1
python -m pip install -r requirements.txt || exit /b 1
call npm.cmd ci || exit /b 1
call npm.cmd run build || exit /b 1
echo AudioExtract ready.
exit /b 0
