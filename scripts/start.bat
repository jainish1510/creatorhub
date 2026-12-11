@echo off
setlocal EnableExtensions
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" ( echo Run scripts\setup.bat first. & pause & exit /b 1 )
if not exist "frontend\dist\index.html" ( echo The interface is not built. Run scripts\setup.bat first. & pause & exit /b 1 )
if "%CH_PORT%"=="" set "CH_PORT=8765"

rem ---- is something already listening on our port?
powershell -NoProfile -Command "try{(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:%CH_PORT%/api/health -TimeoutSec 2).Content}catch{exit 1}" >nul 2>nul
if not errorlevel 1 (
  echo Creator Hub is already running on port %CH_PORT%. Opening it.
  start "" "http://127.0.0.1:%CH_PORT%/"
  exit /b 0
)
netstat -ano | findstr /R /C:":%CH_PORT% .*LISTENING" >nul
if not errorlevel 1 (
  echo Port %CH_PORT% is used by another program. Set a different one, for example:  set CH_PORT=8790 ^& scripts\start.bat
  pause & exit /b 1
)

call ".venv\Scripts\activate.bat"
cd backend
echo Starting Creator Hub on http://127.0.0.1:%CH_PORT%/  ^(this computer only^)
echo Keep this window open while you use the app. Press Ctrl+C to stop.
python run.py
if errorlevel 1 ( echo. & echo Creator Hub stopped with an error. See docs\TROUBLESHOOTING.md & pause )
