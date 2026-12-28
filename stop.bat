@echo off
cd /d "%~dp0"
if not defined AE_DATA set "AE_DATA=%~dp0data"
if exist "%AE_DATA%" echo stop>"%AE_DATA%\stop"
