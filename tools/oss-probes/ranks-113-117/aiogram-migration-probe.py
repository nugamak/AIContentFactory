"""Verify the offline response classifier without initiating a request."""
from collections.abc import AsyncGenerator
from importlib.metadata import version
import json
import platform

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramMigrateToChat, TelegramRetryAfter
from aiogram.methods import SendMessage


class FixtureSession(BaseSession):
    async def close(self):
        pass

    async def make_request(self, *args, **kwargs):
        raise AssertionError("a runtime request would invalidate the offline fixture")

    async def stream_content(self, *args, **kwargs) -> AsyncGenerator[bytes,None]:
        if False:
            yield b""
        raise AssertionError("a runtime download would invalidate the offline fixture")


session = FixtureSession()
bot = Bot(token="123456:offline_fixture_token_shape", session=session)
method = SendMessage(chat_id=1,text="local fixture")
try:
    session.check_response(bot, method, 429, json.dumps({
        "ok":False,"error_code":429,"description":"fixture throttle","parameters":{"retry_after":3},
    }))
except TelegramRetryAfter as exc:
    retry = exc.retry_after
else:
    raise AssertionError("retry status unexpectedly passed")
try:
    session.check_response(bot, method, 400, json.dumps({
        "ok":False,"error_code":400,"description":"fixture migration","parameters":{"migrate_to_chat_id":-10012345},
    }))
except TelegramMigrateToChat as exc:
    migration = exc.migrate_to_chat_id
else:
    raise AssertionError("migration unexpectedly passed")
assert retry == 3 and migration == -10012345
assert method.chat_id == 1
print(json.dumps({
    "platform":platform.system(),"aiogram":version("aiogram"),
    "retryAfterSeconds":retry,"migrationDestination":migration,
    "originalChatUnchanged":method.chat_id==1,"requestsSent":0,
},indent=2))
