@echo off
setlocal
cd /d "%~dp0"
py -3.12 launch.py
if errorlevel 1 (
  echo Startup failed. Review the error above.
  exit /b 1
)
