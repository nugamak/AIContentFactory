"""FastAPI application (localhost only). Phase 2: health and read-only accounts."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from factory import __version__
from factory.backend.database.base import make_engine, make_session_factory
from factory.backend.database.models import Account
from factory.backend.services.config_service import ConfigServiceError, resolve_for_account
from factory.backend.settings import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    engine = make_engine(settings.db_url)
    factory: sessionmaker = make_session_factory(engine)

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
    )
    app.state.settings = settings
    app.state.engine = engine

    def get_session() -> Iterator[Session]:
        with factory() as session:
            yield session

    @app.get("/api/health")
    def health(session: Session = Depends(get_session)) -> dict[str, Any]:
        db_ok = session.execute(text("select 1")).scalar() == 1
        return {"status": "ok" if db_ok else "degraded", "version": __version__, "database": db_ok}

    @app.get("/api/accounts")
    def list_accounts(session: Session = Depends(get_session)) -> list[dict[str, Any]]:
        rows = session.scalars(select(Account).order_by(Account.slug)).all()
        return [
            {"id": a.id, "slug": a.slug, "name": a.name, "status": a.status, "config_version": a.current_version}
            for a in rows
        ]

    @app.get("/api/accounts/{slug}/effective-config")
    def effective_config(slug: str, session: Session = Depends(get_session)) -> dict[str, Any]:
        """Preview only: nothing is frozen until a job is created."""
        try:
            _account, resolved = resolve_for_account(session, slug)
        except ConfigServiceError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"config": resolved.config_json, "config_hash": resolved.config_hash, "sources": resolved.sources}

    return app
