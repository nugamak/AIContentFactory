"""ASGI tests send the same Host that a browser would use. No HTTP sockets are opened."""
from fastapi.testclient import TestClient as ASGIClient


class TestClient(ASGIClient):
    __test__ = False

    def __init__(self, app, **kwargs):
        kwargs.setdefault("base_url", f"http://127.0.0.1:{app.state.settings.port}")
        super().__init__(app, **kwargs)
