@echo off
setlocal EnableExtensions
rem Creator Hub setup for Windows. Safe to re-run. Nothing is downloaded without asking first.
rem Models are NEVER downloaded here; you choose them later in the app (Model Center).
cd /d "%~dp0.."
echo.
echo === Creator Hub setup ===
echo.

rem ---- Python 3.11+
set "PY="
where py >nul 2>nul && py -3 -c "import sys; sys.exit(0 if sys.version_info>=(3,11) else 1)" >nul 2>nul && set "PY=py -3"
if not defined PY (where python >nul 2>nul && python -c "import sys; sys.exit(0 if sys.version_info>=(3,11) else 1)" >nul 2>nul && set "PY=python")
if not defined PY (
  echo [!] Python 3.11 or newer was not found.
  choice /M "Install Python 3.12 now with winget"
  if errorlevel 2 ( echo Install Python from https://www.python.org/downloads/ ^(tick "Add to PATH"^), then run setup.bat again. & exit /b 1 )
  winget install -e --id Python.Python.3.12 || ( echo winget failed. Install Python manually, then re-run. & exit /b 1 )
  echo Python installed. Close this window, open a new one and run setup.bat again so PATH updates.
  exit /b 0
)
echo [ok] Python: %PY%

rem ---- Node 20+ (only needed to build the interface once)
where node >nul 2>nul
if errorlevel 1 (
  if exist "frontend\dist\index.html" (
    echo [ok] Interface is already built, Node.js is not needed.
    goto :venv
  )
  echo [!] Node.js 20 or newer is needed once, to build the interface.
  choice /M "Install Node.js LTS now with winget"
  if errorlevel 2 ( echo Install Node.js from https://nodejs.org/ then run setup.bat again. & exit /b 1 )
  winget install -e --id OpenJS.NodeJS.LTS || ( echo winget failed. & exit /b 1 )
  echo Node installed. Close this window, open a new one and run setup.bat again.
  exit /b 0
)
for /f "tokens=1 delims=." %%v in ('node -v') do set "NODEMAJOR=%%v"
set "NODEMAJOR=%NODEMAJOR:v=%"
if %NODEMAJOR% LSS 20 ( echo [!] Node %NODEMAJOR% is too old, need 20 or newer. & exit /b 1 )
echo [ok] Node.js %NODEMAJOR%

:venv
rem ---- FFmpeg
where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo [!] FFmpeg is required for video and audio features.
  choice /M "Install FFmpeg now with winget"
  if errorlevel 2 ( echo Skipping. Video and audio features will not work until FFmpeg is on PATH. ) else ( winget install -e --id Gyan.FFmpeg )
) else ( echo [ok] FFmpeg )

rem ---- virtual environment + packages
if not exist ".venv\Scripts\python.exe" ( echo Creating virtual environment... & %PY% -m venv .venv || exit /b 1 )
call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip >nul
echo Installing core packages...
pip install -r backend\requirements.txt || ( echo Package install failed. See docs\TROUBLESHOOTING.md & exit /b 1 )

echo.
echo Optional engines (small downloads, but they pull in extra packages):
echo   faster-whisper : speech recognition for transcripts and the clip finder
echo   piper-tts      : text-to-speech voiceovers
choice /M "Install faster-whisper and piper-tts"
if errorlevel 1 if not errorlevel 2 pip install -r backend\requirements-ai.txt || echo Optional engines failed to install. You can retry later; the rest of the app works without them.

rem ---- build interface
if exist "frontend\dist\index.html" (
  echo [ok] Interface already built. Delete frontend\dist to force a rebuild.
) else (
  echo Building the interface...
  pushd frontend
  call npm install --no-audit --no-fund || ( popd & echo npm install failed. & exit /b 1 )
  call npm run build || ( popd & echo Build failed. & exit /b 1 )
  popd
)

echo.
echo Setup finished.
echo Next: double-click start.bat. Then open Model Center to choose and download a model ^(you will see size, license and hardware fit first^).
echo For writing with a local model, Creator Hub needs llama-server ^(llama.cpp^) or Ollama - see docs\MODELS.md.
exit /b 0
