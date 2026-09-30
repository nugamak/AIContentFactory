"""Protection for state-changing requests on localhost (report section AH).

The API listens on 127.0.0.1 only, but any web page open in the same browser
(e.g. one of many AdsPower profiles) can still send requests to localhost.
Every POST / PUT / PATCH / DELETE therefore must:

* carry the header ``X-Factory-Request: 1``. Browsers only send a custom
  header cross-origin after a CORS preflight, and this API allows no foreign
  origin, so a foreign page cannot forge it; and
* if the browser sends an Origin, come from the Control Center itself.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import HTTPException, Request

CSRF_HEADER = "X-Factory-Request"
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]", "::1"})


def allowed_origin(origin: str, ports: set[int]) -> bool:
    parts = urlsplit(origin)
    return parts.scheme == "http" and (parts.hostname or "") in _LOOPBACK_HOSTS and parts.port in ports


async def require_ui_request(request: Request) -> None:
    if request.method in _SAFE_METHODS:
        return
    if request.headers.get(CSRF_HEADER) != "1":
        raise HTTPException(status_code=403, detail=f"missing {CSRF_HEADER} header")
    origin = request.headers.get("origin")
    settings = request.app.state.settings
    if origin and not allowed_origin(origin, {settings.port, settings.ui_dev_port}):
        raise HTTPException(status_code=403, detail="request from a foreign origin")
