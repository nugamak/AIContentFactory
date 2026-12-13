"""Process-local sign-in exercise. Never grants production permissions or credit."""
from __future__ import annotations

import hashlib
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

ROOT = "/api/access-demo"
COOKIE = "factory_access_demo"
SESSION_SECONDS = 900
router = APIRouter(prefix=ROOT, tags=["sandbox"])


class Challenge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")


class Exchange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(pattern=r"^[a-f0-9]{64}$")
    verifier: str = Field(pattern=r"^[a-f0-9]{64}$")


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class Sandbox:
    """One instance per local backend. Serialize consumption, expiry and logout."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.pending: dict[str, tuple[float, str]] = {}
        self.sessions: dict[str, float] = {}

    def prune(self, now: float) -> None:
        self.pending = {k: v for k, v in self.pending.items() if v[0] > now}
        self.sessions = {k: v for k, v in self.sessions.items() if v > now}


@router.post("/begin")
def begin(body: Challenge, request: Request, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    state: Sandbox = request.app.state.access_demo
    with state.lock:
        now = time.monotonic()
        state.prune(now)
        if len(state.pending) >= 64:
            raise HTTPException(429, "DEMO_BUSY")
        code = secrets.token_hex(32)
        state.pending[_hash(code)] = (now + 60, body.digest)
        return {"code": code}


@router.post("/exchange")
def exchange(body: Exchange, request: Request, response: Response) -> dict:
    state: Sandbox = request.app.state.access_demo
    with state.lock:
        now = time.monotonic()
        state.prune(now)
        pending = state.pending.pop(_hash(body.code), None)
        if not pending or not secrets.compare_digest(pending[1], _hash(body.verifier)):
            raise HTTPException(401, "DEMO_EXPIRED")
        if len(state.sessions) >= 64:
            raise HTTPException(429, "DEMO_BUSY")
        state.sessions.pop(_hash(request.cookies.get(COOKIE, "")), None)
        token = secrets.token_hex(32)
        state.sessions[_hash(token)] = now + SESSION_SECONDS
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", path=ROOT)
    return {"sandbox": True}


@router.post("/status")
def status(request: Request, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    token = request.cookies.get(COOKIE)
    state: Sandbox = request.app.state.access_demo
    with state.lock:
        now = time.monotonic()
        state.prune(now)
        remaining = max(0.0, state.sessions.get(_hash(token or ""), now) - now)
    expires = datetime.now(timezone.utc) + timedelta(seconds=remaining)
    return {
        "sandbox": True,
        "state": "active" if remaining else ("expired" if token else "guest"),
        "tier": "trial" if remaining else "local",
        "expires_at": expires.isoformat() if remaining else None,
        "seconds_left": int(remaining),
        "features": ["local", "review", "download"],
        "credits": 0, "paid_limit": 0, "checkout": None, "price": None,
    }


@router.post("/logout")
def logout(request: Request, response: Response) -> dict:
    state: Sandbox = request.app.state.access_demo
    with state.lock:
        state.sessions.pop(_hash(request.cookies.get(COOKIE, "")), None)
    response.headers["Cache-Control"] = "no-store"
    response.delete_cookie(COOKIE, path=ROOT, httponly=True, samesite="strict")
    return {"sandbox": True}
