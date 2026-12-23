@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  python app.py --share --open
) else (
  py app.py --share --open
)
pause
