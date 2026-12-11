# Architecture

```
Browser (React + TS + Vite + Tailwind, Zustand, TanStack Query, Konva, React Flow)
   │  HTTPS-less, 127.0.0.1 only · REST /api/* · WebSocket /ws (progress, tokens, system stats)
FastAPI (Pydantic) ── GuardMiddleware (Host/Origin/token) ── routers
   ├─ SQLite + SQLAlchemy + Alembic (24 tables; migrations run at startup)
   ├─ Job manager: DB-backed queue, lanes gpu(1) / cpu(≤4) / io(3), cancel, retry, pause, restart recovery
   ├─ ResourceManager: one heavy model loaded at a time, keep-warm timer, peak RAM/VRAM sampling, estimator
   ├─ Engines (all local): llama-server or Ollama · faster-whisper · Piper · ComfyUI · FFmpeg · OpenCV
   └─ Model Center: HF client → license classifier → plan + confirm token → resumable verified downloader → registry
```

## Layout

```
backend/app/
  api/         routers (system, projects, assets, models, content, media, planner, brand, growth, workflows, tools, repurpose)
  core/        config, security guard, proc.run (allowlisted argv), errors, logging
  db/          SQLAlchemy models + session; migrations/ (Alembic)
  jobs/        manager, event bus, handlers (llm.*, stt.*, tts.*, image.*, video.*, media.op, workflow.run, repurpose.run…)
  ai/          llm, stt, tts, image (ComfyUI), prompts (content types, assistant tasks, repurpose outputs)
  media/       ffmpeg wrapper, EDL → filter_complex compiler, subtitles, imageops, audioops, clipper
  models_center/  hf, license, registry, downloader
  workflows/   node registry, validation, resumable executor, templates
  services/    prefs, hardware, estimator, resources, storage, projects, pipelines, backup
frontend/src/  features/* (one file per page), components/ (ui kit, shell), lib/ (api, hooks, ws), stores/
catalog/models.json   curated starting points
```

## Key decisions

- **Sequential models.** Only one heavy model is resident; GPU jobs share one worker. A job that cannot fit fails early with `insufficient_resources` instead of crashing the machine.
- **EDL.** Video edits are a typed Edit Decision List compiled to one ffmpeg `filter_complex`; the browser never builds command text.
- **Clip finder.** Transparent heuristics (hook, pace, pauses, audio energy, emphasis, self-containment, scene variety), optionally blended with a local-LLM rating. It states that scores don't predict virality.
- **Workflows.** Step outputs are persisted, so a run can pause at approval, retry the failed step, or resume after a restart without redoing finished steps.
- **Honest failures.** Jobs fail with a code (`model_missing`, `insufficient_resources`…); the UI turns those into "Open Model Center" actions.

## Tests

`backend/tests` (pytest, 63): guard/security, uploads, projects, jobs, Model Center (including a fake local Hub: resume, checksum, corruption, offline), LLM paths against a stand-in server, media pipelines with real ffmpeg, workflows, tools. `frontend/src/__tests__` (vitest): format helpers, API client, store, UI kit. Run both with `./scripts/dev.sh test`.


## Extras layer

`api/extras.py` serves onboarding plans, render-time estimates, brand checks, proxy media (`media.proxy` job, cached in `tmp/proxy`) and the performance report. Frontend helpers: `lib/history.ts` (undo/redo), `lib/textedit.ts`, `lib/abtest.ts` (Wilson interval + two-proportion test), `lib/research.ts`. Research and A/B data reuse `AnalysisNote`; no new migrations.
