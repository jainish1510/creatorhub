# Troubleshooting

Use **Settings → Logs & diagnostics → Create diagnostic report** to collect versions, hardware and recent errors (secrets and home-folder paths are redacted). Review it before sharing.

## The app won't start

| Symptom | Fix |
| --- | --- |
| `Run scripts\setup.bat first` | The virtual environment or built interface is missing. Run setup. |
| "Port 8765 is used by another program" | `set CH_PORT=8790` then run `scripts\start.bat` again. |
| Browser shows "Creator Hub API is running — frontend not built" | Run `setup.bat` again, or `npm install && npm run build` in `frontend`. |
| Blank page or "Forbidden" | Open the app from the address `start.bat` printed (`127.0.0.1` or `localhost`) — other hostnames are rejected on purpose. After a restart, reload the tab: the access token changes each launch. |
| `pip install` fails | Check your internet connection and that Python is 3.11+. Re-run setup; it is safe to repeat. |

## Features say a model or engine is missing

That message is deliberate — nothing is faked. Open **Model Center**.

- **"llama-server was not found"**: install llama.cpp's `llama-server` (see [MODELS.md](MODELS.md)) or start Ollama.
- **"faster-whisper isn't installed"**: `pip install faster-whisper` inside `.venv`, restart.
- **Piper not installed**: `pip install piper-tts`.
- **Image generation not set up**: install ComfyUI, set its folder in Settings → Engines, install an image model.
- **FFmpeg missing**: `winget install Gyan.FFmpeg`, then open a new terminal and restart Creator Hub.

## Out of memory / very slow

- Turn on **Low-memory mode** (Settings → Engines & performance).
- Use a smaller model or a lower quantization (Q4_K_M → Q3_K_M), or a smaller image size.
- Close other GPU programs; the dashboard shows RAM/VRAM. Creator Hub runs only one heavy model at a time.
- "Not enough memory for this" means the estimator expected a failure and stopped before loading. Pick a smaller model or choose *CPU only* in settings.
- `llama-server exited while loading` — the model did not fit; see above.

## Downloads

- *Hugging Face unreachable*: check your connection, proxy or whether Offline mode is on (Settings → General).
- *Checksum mismatch*: the partial file is discarded; resume to try again.
- *Not enough disk space*: free space or change the models folder in Settings → Storage.
- *Gated / 401*: accept the terms on the model page and add your token in Settings → General.

## Video

- Render fails immediately: confirm FFmpeg is installed (Dashboard → This computer).
- Captions don't appear: choose a subtitle file in the Editor's *Captions* panel, or enable *Burn captions* in the clip finder.
- NVENC is used automatically when available; otherwise software x264 (slower).

## Projects and data

- **Backups**: Settings → Backup. Restore is applied at the next start and keeps a copy of your current database.
- Moving the data folder: set `CH_DATA_ROOT` before starting, or change folders in Settings → Storage (existing files stay where they are).
- Deleted files go to the app's trash folder; *Empty trash* is permanent.
