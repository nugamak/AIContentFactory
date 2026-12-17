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

from fastapi import HTTPException, Request

CSRF_HEADER = "X-Factory-Request"
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def _authorities(host: str, port: int) -> set[str]:
    # Settings validates the bind address. Never derive allowed hosts from HTTP forwarding headers.
    literal = f"[{host}]" if ":" in host else host
    names = {"127.0.0.1", "localhost", "[::1]", literal.lower()}
    return {f"{name}:{port}" for name in names} | (names if port == 80 else set())


def boundary_error(request: Request) -> int | None:
    """Run before routing, including OpenAPI, static files and the SPA fallback."""
    settings = request.app.state.settings
    allowed = _authorities(settings.host, settings.port)
    hosts = request.headers.getlist("host")
    if len(hosts) != 1 or hosts[0].lower() not in allowed:
        return 400
    origins = request.headers.getlist("origin")
    if origins:
        if settings.ui_dev_port:
            allowed |= _authorities(settings.host, settings.ui_dev_port)
        if len(origins) != 1 or origins[0].lower() not in {"http://" + name for name in allowed}:
            return 403
    if request.method not in _SAFE_METHODS and request.headers.get("sec-fetch-site") == "cross-site":
        return 403
    return None


async def require_ui_request(request: Request) -> None:
    if request.method in _SAFE_METHODS:
        return
    if request.headers.getlist(CSRF_HEADER) != ["1"]:
        raise HTTPException(status_code=403, detail=f"missing {CSRF_HEADER} header")
