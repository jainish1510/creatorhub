from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import ValidationError

from .api import assets, brand, content, extras, growth, media, models, planner, projects, repurpose, system, tools, workflows
from .core.config import Settings, get_settings, set_settings
from .core.errors import AppError
from .core.logging import setup_logging
from .core.security import GuardMiddleware
from .db import session as dbs
from .jobs import handlers  # noqa: F401  (registers job handlers)
from .jobs.bus import bus
from .jobs.manager import manager
from .models_center import downloader  # noqa: F401  (registers download handler)
from .services import backup

log = logging.getLogger("creatorhub")
Image.MAX_IMAGE_PIXELS = 100_000_000  # decompression-bomb guard for every image the app opens


_index_cache: dict = {}


def _index_html(idx: Path) -> str:
    """index.html with the per-launch token injected; re-read only when the file changes."""
    mt = idx.stat().st_mtime_ns
    key = (str(idx), mt, get_settings().token)
    if _index_cache.get("key") != key:
        _index_cache["key"], _index_cache["html"] = key, idx.read_text("utf-8").replace("</head>", f'<meta name="ch-token" content="{get_settings().token}"></head>', 1)
    return _index_cache["html"]


def create_app(settings: Settings | None = None, start_jobs: bool = True) -> FastAPI:
    if settings:
        set_settings(settings)
    s = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        restored = backup.apply_pending_restore()
        dbs.init_engine(s.db_path)
        from .services import prefs

        prefs.invalidate()
        dbs.migrate(s.db_path)
        setup_logging()
        with dbs.session_scope() as db:
            from .workflows.engine import seed_templates

            seed_templates(db)
        bus.bind(asyncio.get_running_loop())
        if start_jobs:
            manager.start()
        if restored:
            log.info("Restored backup %s", restored)
        log.info("Creator Hub started on http://%s:%s", s.host, s.port)
        yield
        manager.shutdown()

    app = FastAPI(title="Creator Hub", version=system.VERSION, lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.add_middleware(GuardMiddleware)

    @app.exception_handler(AppError)
    async def app_error(_: Request, e: AppError):
        return JSONResponse({"error": {"code": e.code, "message": e.message, "details": e.details}}, status_code=e.status)

    @app.exception_handler(httpx.HTTPError)
    async def net_error(_: Request, e: httpx.HTTPError):
        return JSONResponse({"error": {"code": "network", "message": "Couldn't reach the remote server (Hugging Face or a local engine). Check your internet connection and Offline mode, then try again.", "details": {"type": type(e).__name__}}}, status_code=502)

    @app.exception_handler(OverflowError)
    async def too_big(_: Request, e: OverflowError):  # e.g. /assets/99999999999999999999: no such row, not a server error
        return JSONResponse({"error": {"code": "not_found", "message": "Not found", "details": {}}}, status_code=404)

    @app.exception_handler(ValidationError)
    async def pyd_error(_: Request, e: ValidationError):
        return JSONResponse({"error": {"code": "invalid", "message": "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:3]), "details": {}}}, status_code=422)

    for r in (system.router, assets.router, projects.router, models.router, content.router, media.router, planner.router, brand.router, growth.router, workflows.router, tools.router, repurpose.router, extras.router):
        app.include_router(r, prefix="/api")
    app.include_router(system.ws_router)

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        dist = get_settings().frontend_dist
        if path.startswith("api/") or path == "ws":
            return JSONResponse({"error": {"code": "not_found", "message": "Not found"}}, status_code=404)
        f = (dist / path).resolve()
        if path and f.is_file() and dist.resolve() in f.parents:
            # Vite emits content-hashed names under /assets, so they can be cached forever
            return FileResponse(f, headers={"Cache-Control": "public, max-age=31536000, immutable"} if path.startswith("assets/") else {"Cache-Control": "no-cache"})
        idx = dist / "index.html"
        if not idx.exists():
            return HTMLResponse("<h1>Creator Hub API is running</h1><p>The frontend is not built yet. Run <code>npm run build</code> in /frontend, or use the Vite dev server.</p>", status_code=200)
        return HTMLResponse(_index_html(idx), headers={"Cache-Control": "no-store"})

    return app
