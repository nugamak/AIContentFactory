"""FastAPI application (localhost only): the Control Center API and, once built, its UI.

Phase 2: health, accounts, effective config. Phase 4: system status and
telemetry, discovery editing, queue and workers, connections, providers,
logs, and serving the built web UI from frontend/dist. Phase 5: Discovery
profiles, runs and results. S1: local source upload and start of a pipeline run.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from factory import __version__
from factory.backend.api.routes import prompt_sets
from factory.backend.api.routes import accounts, creative, discovery, integrations, pipeline_runs, queue, review, social, source_rights, system
from factory.backend.api.routes import access_demo, avatar, social_daily, socpublic
from factory.backend.api.security import boundary_error, require_ui_request
from factory.backend.database.base import make_engine, make_session_factory
from factory.backend.services.telemetry import Telemetry
from factory.backend.services.youtube_verification import ChannelVerification
from factory.backend.settings import Settings, get_settings

# Scripts only from this origin; inline styles are needed by React style props.
# Images may also come from YouTube's thumbnail host: Discovery shows the
# official thumbnail URL from the API and never copies or caches the image (§29A).
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob: https://i.ytimg.com; "
    "font-src 'self' data:; connect-src 'self'; media-src 'self' blob:; frame-ancestors 'none'; "
    "base-uri 'none'; form-action 'self'"
)


def create_app(settings: Settings | None = None, *, ui_dir: Path | None = None) -> FastAPI:
    settings = settings or get_settings()
    engine = make_engine(settings.db_url)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        engine.dispose()

    app = FastAPI(
        title="AI Content Factory",
        version=__version__,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
        dependencies=[Depends(require_ui_request)],
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.youtube_verification = ChannelVerification(settings, engine)
    app.state.session_factory = make_session_factory(engine)
    app.state.telemetry = Telemetry(settings)
    app.state.access_demo = access_demo.Sandbox()
    app.include_router(access_demo.router)
    app.include_router(prompt_sets.router)
    app.include_router(social.batch_router)
    app.include_router(social_daily.router)
    if settings.socpublic_enabled:
        app.include_router(socpublic.router)

    for module in (system, accounts, creative, discovery, queue, integrations, pipeline_runs, review, social, source_rights, avatar):
        app.include_router(module.router)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(_request: Request, exc: RequestValidationError) -> Response:
        # Pydantic's input/ctx and custom validator messages can contain credentials.
        # Unknown keys and mapping indices may themselves carry caller-controlled data.
        errors = [{"loc": error.get("loc", ())[:1], "type": error["type"], "msg": "Invalid request field"}
                  for error in exc.errors()]
        return JSONResponse({"detail": errors}, status_code=422, headers={"Cache-Control": "no-store"})

    @app.middleware("http")
    async def security_headers(request: Request, call_next):  # type: ignore[no-untyped-def]
        denied = boundary_error(request)
        if denied:
            return Response(status_code=denied, headers={"Cache-Control": "no-store"})
        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        if not request.url.path.startswith("/api/docs"):
            response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        return response

    _mount_ui(app, ui_dir or settings.project_root / "frontend" / "dist")
    return app


def _mount_ui(app: FastAPI, dist: Path) -> None:
    """Serve the built single-page app; every non-API path returns index.html."""
    index = dist / "index.html"
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> Response:
        if path.startswith("api/") or path == "api":
            raise HTTPException(status_code=404, detail="not found")
        if not index.is_file():
            return Response(
                "The web UI is not built yet. Run:  cd frontend  &&  npm ci  &&  npm run build",
                media_type="text/plain", status_code=503,
            )
        candidate = (dist / path).resolve()
        if path and candidate.is_file() and dist.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
