# Creator Hub

A free, local-first AI studio for content creators. It runs on your own Windows PC (a 4–6 GB NVIDIA GPU, 8 GB RAM and limited disk are enough to start). You write, edit video, make images and thumbnails, plan posts and build automations, **with no cloud AI, no API keys and no accounts**.

- **Local only.** The server listens on `127.0.0.1`. Your files, prompts and projects never leave the machine.
- **No model is downloaded without your confirmation.** Model Center shows size, license and hardware fit first.
- **Honest by design.** If a model or engine is missing, the app says so and offers to open Model Center. There is no mock AI and no canned output.
- **Never posts for you.** The planner is a reminder tool. Clip and title scores are simple rules, not predictions of views.

## What's inside

| Area | What you can do |
| --- | --- |
| **Create** | 20 content types (scripts, posts, captions, newsletters…), 1–4 streamed variations, brand-kit tone, writing assistant (hooks, titles, SEO, rewrite…) |
| **Video Studio** | Timeline editor (split, trim, speed, fades, crop/aspect, music with ducking, burned captions, presets), **clip finder** (transcript → scored candidates → editable timestamps → render), silence removal, compress, convert |
| **Image Studio** | Text-to-image and image-to-image through local ComfyUI; background removal/replace, upscale, object removal, crop, memes |
| **Thumbnail Studio** | Layer editor (images, text, shapes), safe zones, templates, PNG/JPG export to the library |
| **Audio Studio** | Piper voiceovers, faster-whisper transcription, normalize / de-noise / trim / merge / music mix, script-to-audio subtitle sync, voice-consent records |
| **Repurpose** | One transcript or article → Shorts concepts, posts, newsletters… with provenance |
| **Content Planner** | Calendar, board, drafts, ideas, goals, campaigns, `.ics` export |
| **Growth Lab** | Rule-based title and hook checkers, keyword grouping, **your own imported analytics** (clearly separate from AI estimates) |
| **Automation Studio** | Visual workflows with typed connections, approval before anything is saved, retry from the failed step |
| **Library · Brand Kit · Projects · Tools** | Searchable assets (originals are read-only), brand kits, project versions with autosave, 27 small utilities |
| **Model Center** | Hugging Face search, license classification, resumable verified downloads, hardware fit estimates, local file and Ollama import |

## Quick start (Windows)

1. Install [Python 3.11+](https://www.python.org/downloads/) (tick **Add to PATH**). Node.js 20+ and FFmpeg are installed for you by `setup.bat` if you agree (via winget).
2. Double-click **`scripts\setup.bat`**. It creates a virtual environment, installs packages, asks before installing optional engines, and builds the interface.
3. Double-click **`scripts\start.bat`**. Your browser opens at `http://127.0.0.1:8765/`.
4. Open **Model Center** and choose a model (see [docs/MODELS.md](docs/MODELS.md)). Start small.

Linux/macOS (development): `./scripts/dev.sh setup && ./scripts/dev.sh start`.

## Where things are stored

Everything lives in `%USERPROFILE%\CreatorHub` (override with the `CH_DATA_ROOT` environment variable, or per-folder in **Settings → Storage**): database, library, projects, models, backups, logs. Use **Settings → Backup** before upgrading.

## Clip Studio (Video Studio)

- **Timeline**: a strip-based, multi-track editor. Video pieces from several files merge on one track; **Voice / SFX** and **Music** tracks hold sounds you place anywhere; a **Captions** track holds timed captions. Drag pieces to reorder, drag edges to trim, snap to edges and markers, zoom, split, delete, undo/redo.
- **Crop** each piece on the preview (drag handles, or pick 9:16, 1:1, 4:5, 16:9), **markers** on the ruler (copy them as YouTube chapters), per-piece speed, volume and fades, and music that lowers itself while someone speaks.
- **AI clips**: find candidate moments from a transcript, then render them as shorts, or **send them to the timeline** to refine.
- **Captions**: auto-caption with your local Whisper model (they follow your cuts, reordering and speed changes), import SRT/VTT, edit text and timing, pick a style, burn in and/or save an `.srt`.
- **Export**: presets, aspect/fit/resolution, a 5-second preview from the playhead, and an honest render-time estimate.
- Keyboard: `Space` play, `S` split, `M` marker, `C` crop, `Del` delete, `J`/`L` ±5 s, arrows step frames, `Ctrl/⌘+Z` undo.

## Roadmap (not built yet)

- **Add models from Hugging Face model cards** — paste a model card or repo link and have Creator Hub read the card (task, license, files, size, quantizations) and register it with the right engine, with the same confirmation, size, licence and hardware warnings as today. Today you add models through Model Center search or by importing a local file.

## Workflow helpers

- **Setup guide** (first run, or Ctrl+K): pick what you make, get a hardware-aware model plan. Nothing downloads until you confirm in Model Center.
- **Undo/redo** and keyboard shortcuts (`?` lists them) in the Video editor; a 5-second **Preview** and an honest render-time estimate based on your own past renders.
- **Edit by text**: delete words, filler words and long pauses from the transcript, then render.
- **Recipes**: one-click presets over the workflow engine.
- **Research notebook** and **A/B tests** (Growth Lab): you paste your own research and your own real numbers; the app never scrapes trends, and refuses to call a winner below 1000 impressions or p ≥ 0.05.
- **Brand check**, **proxy previews** for large videos, **Why is it slow?** (Settings), and a **caption quality** tool.

## Hardware notes

Creator Hub never assumes your GPU is big enough. It loads **one heavy model at a time**, unloads it after use, queues GPU work, and offers **Low-memory mode** and CPU fallback. Estimates in Model Center are labelled as estimates.

## Testing status

| Area | Result | Notes |
| --- | --- | --- |
| Backend (pytest) | 169 passing | security and adversarial input, boundaries, latency budgets, job-queue concurrency, subprocess control, model center, media pipelines, workflows |
| Frontend | type-checks, builds, 54 unit tests; axe-core accessibility scan (WCAG A/AA) of every page | every page loaded in headless Chromium without console or API errors; a real import → clip-find → render flow was driven end to end |
| **Not verified** | — | Windows scripts (`*.bat`), NVIDIA/NVML and NVENC paths, and runs of real models: llama.cpp, faster-whisper, Piper, ComfyUI, and the live Hugging Face site. These were developed on Linux without a GPU. Tests cover their protocols with stand-in local servers and cover the honest "not installed" paths. Expect to report issues on first use. |

## More

- [Model installation guide](docs/MODELS.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Security model](docs/SECURITY.md)

Models you download carry their own licenses. Check each model card before commercial use; Creator Hub shows what the repository declares but cannot give legal advice.
