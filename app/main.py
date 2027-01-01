"""VoiceOps — FastAPI app serving the React frontend + /api/* directly.

One service, one Sprite. SQLite on persistent disk (WAL). No external DB,
no queue. The frontend is a React + TypeScript + shadcn/ui build
(frontend/dist, built by Vite); FastAPI serves its static shell and
assets. All business logic lives in /api — the frontend is only a view.
Read-only: VoiceOps observes production systems; it never deploys,
restarts or mutates them.
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

from app import config
from app.api import routes
from app.core.errors import ApiError, error_response
from app.core.logging import setup_logging
from app.core.security import is_authenticated
from app.database.migrations import migrate

log = setup_logging()
BASE_DIR = Path(__file__).resolve().parent.parent
DIST_DIR = BASE_DIR / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    migrate()
    log.info("voiceops started", extra={"extra": {
        "pinecone": config.pinecone_configured(),
        "box": config.box_configured(),
        "deepgram": config.deepgram_configured(),
        "github": config.github_configured(),
        "local_index": config.LOCAL_INDEX,
        "auth": config.auth_enabled(),
    }})
    # Events are NEVER seeded automatically. The workspace opens with
    # exactly the events the operator synced — nothing else.
    if config.LOCAL_INDEX and not config.pinecone_configured():
        from app.api.routes import _refresh_local_index

        _refresh_local_index()
        log.info("local index built", extra={"extra": {"events": routes._local_state["events"]}})
    yield


app = FastAPI(title="VoiceOps", version="1.0.0", docs_url=None, redoc_url=None, lifespan=lifespan)

app.include_router(routes.router)


@app.exception_handler(ApiError)
async def api_error_handler(request: Request, exc: ApiError):
    return error_response(request, exc)


@app.get("/")
async def index(request: Request):
    if not is_authenticated(request):
        # Login gate is rendered by the same page (React shows the login card).
        pass
    dist_index = DIST_DIR / "index.html"
    if dist_index.exists():
        return HTMLResponse(dist_index.read_text())
    return HTMLResponse(
        "<h1>VoiceOps</h1><p>The frontend build is missing. Run the build first.</p>",
        status_code=503,
    )


# Vite build output: /assets/* (hashed JS/CSS) and /fonts/* (self-hosted
# Inter woff2). Long cache is safe because asset filenames change with
# every build and the font file is versioned with the package.
if (DIST_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=DIST_DIR / "assets"), name="assets")
if (DIST_DIR / "fonts").exists():
    app.mount("/fonts", StaticFiles(directory=DIST_DIR / "fonts"), name="fonts")


@app.middleware("http")
async def cache_static_assets(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith(("/assets/", "/fonts/")):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8080")),
        log_level="info",
    )
