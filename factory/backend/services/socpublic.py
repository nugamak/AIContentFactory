"""Account-scoped Socpublic v2 observation and local promotion planning."""

import asyncio
import json
import re
from decimal import Decimal

import httpx
from sqlalchemy import select

from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job
from factory.backend.jobs.control import read_state, write_state
from factory.backend.jobs.queue import X_UPLOAD_STAGE
from factory.backend.jobs.states import JobState
from factory.backend.review.service import ReviewError
from factory.backend.services.youtube_google import VerificationError
from factory.backend.services.youtube_verification import WindowsVault

VAULT_SERVICE = "AIContentFactory/Socpublic/v2"
URL = "https://socpublic.com/api/v2"
ORDER_ID = re.compile(r"[1-9][0-9]{0,18}")
KEY_FORMAT = re.compile(r"[!-~]{16,256}")
MONEY = re.compile(r"(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,8})?")
MAX_REPLY = 256 * 1024
ORDER_STATES = {
    "pending": "PENDING", "in progress": "IN_PROGRESS", "processing": "PROCESSING",
    "completed": "COMPLETED", "partial": "PARTIAL", "canceled": "CANCELED", "cancelled": "CANCELED",
}


def store_key(vault: WindowsVault, account: str, key: str | None) -> None:
    if key is not None and not KEY_FORMAT.fullmatch(key):
        raise ReviewError("SOCPUBLIC_INVALID_KEY", "Enter a Socpublic API key without spaces.", 422)
    try:
        if key is not None or vault.read(VAULT_SERVICE, account) is not None:
            vault.write(VAULT_SERVICE, account, key)
    except VerificationError:
        raise ReviewError("SOCPUBLIC_VAULT_UNAVAILABLE", "Windows Credential Manager is unavailable.", 503) from None


def stored_key(vault: WindowsVault, account: str) -> str | None:
    try:
        return vault.read(VAULT_SERVICE, account)
    except VerificationError:
        raise ReviewError("SOCPUBLIC_VAULT_UNAVAILABLE", "Windows Credential Manager is unavailable.", 503) from None


def _posts(conn, account: str, job_id: str | None = None):
    query = select(Job.id, Job.payload, Job.result).where(
        Job.account_id == account, Job.stage == X_UPLOAD_STAGE, Job.state == JobState.COMPLETED
    )
    if job_id is not None:
        query = query.where(Job.id == job_id)
    posts = []
    for row in conn.execute(query.order_by(Job.created_at.desc(), Job.id.desc())):
        payload, result = row.payload, row.result or {}
        post_id, digest = result.get("post_id"), payload.get("sha256")
        # Social Hub simulations use a different job stage and cannot supply this receipt.
        if (payload.get("account_id") == account and result.get("phase") == "POST_CONFIRMED"
                and isinstance(post_id, str) and ORDER_ID.fullmatch(post_id)
                and isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest)
                and payload.get("edit_version_id") and payload.get("artifact_id")):
            posts.append({"job_id": row.id, "post_id": post_id, "url": f"https://x.com/i/web/status/{post_id}",
                          "edit_id": payload["edit_version_id"], "artifact_id": payload["artifact_id"],
                          "sha256": digest})
            if len(posts) == 100:
                break
    return posts


def _draft_key(account: str) -> str:
    return f"socpublic.draft.{account}"


def local_state(engine, account: str, vault: WindowsVault):
    try:
        connection = "KEY_STORED" if stored_key(vault, account) is not None else "NO_KEY"
    except ReviewError:
        connection = "VAULT_UNAVAILABLE"
    with engine.connect() as conn:
        return {"connection": connection, "posts": _posts(conn, account),
                "draft": read_state(conn, _draft_key(account)), "launch_available": False}


def save_draft(engine, account: str, job_id: str, cap_rub: str | None):
    with write_transaction(engine) as conn:
        posts = _posts(conn, account, job_id)
        if not posts:
            raise ReviewError("SOCPUBLIC_POST_REQUIRED", "Select a confirmed X post from this account.", 404)
        draft = {"post": posts[0], "cap_rub": cap_rub, "total_cost_rub": None,
                 "spent_rub": None, "remaining_budget_rub": None, "state": "LOCAL_DRAFT"}
        write_state(conn, _draft_key(account), draft, actor="ui")
        return draft


def _text(value, key: str) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= 200 or not value.isprintable() or key in value:
        raise ValueError
    return value


def _number(value, pattern: re.Pattern) -> str:
    if type(value) not in (int, str, Decimal) or not pattern.fullmatch(str(value)):
        raise ValueError
    return str(value)


def _catalog(raw, key: str):
    if not isinstance(raw, list) or len(raw) > 1000:
        raise ValueError
    services = []
    for row in raw:
        minimum = int(_number(row["min"], ORDER_ID))
        maximum = int(_number(row["max"], ORDER_ID))
        if minimum > maximum:
            raise ValueError
        services.append({"id": _number(row["service"], ORDER_ID), "name": _text(row["name"], key),
                         "category": _text(row["category"], key), "min": minimum, "max": maximum,
                         "rate_per_1000_rub": _number(row["rate"], MONEY)})
    if len({s["id"] for s in services}) != len(services):
        raise ValueError
    return services


def _money_rub(raw, field: str) -> str:
    if raw["currency"] != "RUB":
        raise ValueError
    return _number(raw[field], MONEY)


def _order(raw, order: str):
    status = raw["status"]
    if not isinstance(status, str):
        raise ValueError
    return {"id": order, "state": ORDER_STATES.get(status.lower(), "UNKNOWN"),
            "remaining_executions": _number(raw["remains"], re.compile(r"[0-9]{1,19}")),
            "per_execution_rub": _money_rub(raw, "charge"),
            "spent_rub": None, "remaining_budget_rub": None, "post_binding_verified": False}


async def _read(http: httpx.AsyncClient, form: dict[str, str]):
    async with http.stream(
        "POST", URL, data=form, headers={"Accept": "application/json", "Accept-Encoding": "identity"}
    ) as response:
        response.raise_for_status()
        if response.headers.get("content-encoding", "identity") != "identity":
            raise ValueError
        body = bytearray()
        async for part in response.aiter_bytes(chunk_size=8192):
            body.extend(part)
            if len(body) > MAX_REPLY:
                raise ValueError
    raw = json.loads(body, parse_float=Decimal)
    if isinstance(raw, dict) and "error" in raw:
        raise ReviewError("SOCPUBLIC_PROVIDER_REFUSED", "Socpublic refused the read. Check the key and allowed IP.", 502)
    return raw


async def inspect(key: str, *, order: str | None, transport: httpx.AsyncBaseTransport | None = None):
    if order is not None and not ORDER_ID.fullmatch(order):
        raise ReviewError("SOCPUBLIC_ORDER_INVALID", "Enter a numeric Socpublic order ID.", 422)
    try:
        async with asyncio.timeout(12), httpx.AsyncClient(
            transport=transport, timeout=5, trust_env=False, follow_redirects=False
        ) as http:
            services = _catalog(await _read(http, {"key": key, "action": "services"}), key)
            balance = _money_rub(await _read(http, {"key": key, "action": "balance"}), "balance")
            result = None
            if order is not None:
                result = _order(await _read(http, {"key": key, "action": "status", "order": order}), order)
        observation = {"connection": "READ_VERIFIED", "balance_rub": balance, "services": services, "order": result}
        if key in json.dumps(observation, ensure_ascii=False):
            raise ValueError
        return observation
    except (TimeoutError, httpx.TimeoutException):
        raise ReviewError("SOCPUBLIC_TIMEOUT", "Socpublic did not finish the read in time.", 504) from None
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in {401, 403}:
            raise ReviewError("SOCPUBLIC_PROVIDER_REFUSED", "Socpublic refused the read. Check the key and allowed IP.", 502) from None
        raise ReviewError("SOCPUBLIC_UNREACHABLE", "Socpublic read is unavailable.", 502) from None
    except httpx.RequestError:
        raise ReviewError("SOCPUBLIC_UNREACHABLE", "Socpublic read is unavailable.", 502) from None
    except (ValueError, KeyError, TypeError, RecursionError):
        raise ReviewError("SOCPUBLIC_REPLY_UNVERIFIED", "Socpublic returned an unverified response.", 502) from None
