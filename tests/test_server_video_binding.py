"""An accepted server operation may only be read using its original model and input shape."""
import httpx
import pytest

from factory.backend.core.ids import sha256_hex
from factory.backend.creative.muse import PollLater
from factory.backend.creative.replicate_result import ResultError
from factory.backend.creative.server_video import ServerVideo, inputs, profile


def test_server_receive_checks_the_saved_input_before_polling(tmp_path):
    origin = "https://example.invalid"
    saved = profile(origin, "demo/v1")
    replacement = profile(origin, "demo/v2")
    request = inputs(saved, "Same shot", "9:16")
    prompt_hash = sha256_hex(request["prompt"])
    operation, key = "video_123", "a" * 64
    seen = []

    def respond(req):
        seen.append((req.method, req.url.path))
        return httpx.Response(200, json={"object": "video", "id": operation, "status": "in_progress",
                                         "model": replacement["model"], "request_key": key})

    client = ServerVideo(replacement, httpx.MockTransport(respond), key)
    path = tmp_path / "out.mp4"
    current = client.inputs(request["prompt"], "9:16")
    for invalid in (request, {**current, "ratio": "1:1"}, {**current, "duration": 30},
                    {**current, "extra": True}, {**current, "prompt": None}, {}):
        with pytest.raises(ResultError, match="SERVER_REQUEST_INVALID"):
            client.create(invalid, "")
        with pytest.raises(ResultError, match="SERVER_REQUEST_INVALID"):
            client.receive(operation, invalid, prompt_hash, path, None)
        assert not seen

    with pytest.raises(PollLater, match="MUSE_PENDING"):
        client.receive(operation, current, prompt_hash, path, None)
    assert seen == [("GET", f"/v1/videos/{operation}")]
    assert not path.exists()
