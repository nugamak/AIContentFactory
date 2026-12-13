"""Exercise Telegram response handling without an external transport or credentials."""
import asyncio
import json
from urllib.parse import urlparse

from telegram import Bot
from telegram.error import RetryAfter
from telegram.request import BaseRequest


class FixtureRequest(BaseRequest):
    def __init__(self):
        self.methods = []

    @property
    def read_timeout(self):
        return 2

    async def initialize(self):
        pass

    async def shutdown(self):
        pass

    async def do_request(self, url, method, request_data=None, **timeouts):
        operation = urlparse(url).path.rsplit("/", 1)[-1]
        self.methods.append(operation)
        if operation == "getMe":
            status, body = 200, {"ok": True, "result": {"id": 123, "is_bot": True, "first_name": "Fixture"}}
        elif operation == "sendMessage" and self.methods.count(operation) == 1:
            status, body = 200, {"ok": True, "result": {
                "message_id": 41, "date": 1700000000, "chat": {"id": 7, "type": "private"},
                "text": "Synthetic Review receipt",
            }}
        elif operation == "sendMessage":
            status, body = 429, {"ok": False, "error_code": 429, "description": "Fixture throttle",
                                 "parameters": {"retry_after": 3}}
        else:
            raise AssertionError(operation)
        return status, json.dumps(body).encode()


async def probe():
    requests, updates = FixtureRequest(), FixtureRequest()
    async with Bot("12345:fixture-only", request=requests, get_updates_request=updates) as bot:
        sent = await bot.send_message(7, "Synthetic Review receipt")
        assert sent.message_id == 41
        try:
            await bot.send_message(7, "Synthetic second receipt")
        except RetryAfter as error:
            seconds = error.retry_after
            if hasattr(seconds, "total_seconds"):
                seconds = seconds.total_seconds()
        else:
            raise AssertionError("Expected rate-limit response")
    assert requests.methods == ["getMe", "sendMessage", "sendMessage"] and not updates.methods
    assert seconds == 3
    return {"operations_on_fixture": requests.methods, "receipt_id": sent.message_id,
            "retry_after_s": seconds, "library_retries": 0, "real_network_requests": 0}


print(json.dumps(asyncio.run(probe()), indent=2))
