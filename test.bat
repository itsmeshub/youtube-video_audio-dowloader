@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe call setup.bat
call .venv\Scripts\activate.bat || goto fail
python test_app.py || goto fail
python test_video.py || goto fail
python test_manager.py || goto fail
node --test display.test.js || goto fail
echo All local checks passed
pause
exit /b 0
:fail
echo Tests failed
pause
exit /b 1
