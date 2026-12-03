"""Local rehearsal of version-bound grant storage. This module never dispatches a provider request."""
import hmac
import json
from dataclasses import asdict, dataclass, replace
from datetime import datetime

from sqlalchemy import select

from factory.backend.core.ids import hash_payload, utcnow
from factory.backend.database.base import write_transaction
from factory.backend.review.service import ReviewError
from factory.backend.services.social_providers import CATALOG
from factory.backend.services.social_tables import links
from factory.backend.services.youtube_google import VerificationError
from factory.backend.services.youtube_verification import WindowsVault


@dataclass(frozen=True)
class Binding:
    account: str
    connection: str
    platform: str
    external: str
    revision: int

    @property
    def locator(self):
        return "AIContentFactory/Social/FixtureGrant/" + hash_payload(asdict(self))


def _row(conn, account, connection):
    row = conn.execute(select(links).where(links.c.id == connection, links.c.account_id == account)).mappings().one_or_none()
    if row is None:
        raise ReviewError("SOCIAL_CONNECTION_NOT_FOUND", "Unknown destination for this account.", 404)
    return row


def _binding(row):
    return Binding(row["account_id"], row["id"], row["platform"], row["external_id"], row["version"])


def _result(row, state, missing=()):
    return {"state": state, "revision": row["version"], "missing_scopes": sorted(missing), "live_verified": False}


def _record_status(row, raw, now):
    if raw is None:
        return _result(row, "CREDENTIAL_MISSING")
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or data["binding"] != asdict(_binding(row)):
            return _result(row, "INVALID_RECORD")
        ext, scopes, expires, credential = (data[key] for key in ("verified_subject", "scopes", "expires_at", "credential"))
        if (ext != row["external_id"] or not isinstance(scopes, list) or not all(isinstance(v, str) for v in scopes)
                or not isinstance(credential, str) or not credential):
            return _result(row, "INVALID_RECORD")
        expires = datetime.fromisoformat(expires)
        if expires.tzinfo is None:
            return _result(row, "INVALID_RECORD")
        if expires <= now:
            return _result(row, "EXPIRED")
        missing = set(CATALOG[row["platform"]]["required_scopes"]) - (set(scopes) & set(row["scopes"]))
        return _result(row, "MISSING_SCOPES", missing) if missing else _result(row, "CACHED_UNVERIFIED")
    except (KeyError, TypeError, ValueError, RecursionError):
        return _result(row, "INVALID_RECORD")


def cached_diagnosis(engine, account, connection_id, *, expected_version=None, vault=None, now=None):
    """Explicit, local, read-only check. Never touches the separate YouTube or X credentials."""
    with engine.connect() as conn:
        row = _row(conn, account, connection_id)
    if expected_version is not None and expected_version != row["version"]:
        return _result(row, "BINDING_CHANGED")
    if row["auth_state"] != "MOCK_GRANTED":
        return _result(row, "REVOKED")
    store = WindowsVault() if vault is None else vault
    try:
        result = _record_status(row, store.read(_binding(row).locator, "grant"), now or utcnow())
    except VerificationError:
        result = _result(row, "STORE_UNAVAILABLE")
    with engine.connect() as conn:
        current = _row(conn, account, connection_id)
    return result if _binding(row) == _binding(current) else _result(current, "BINDING_CHANGED")


def _forget(store, binding):
    if store.read(binding.locator, "grant") is not None:
        store.write(binding.locator, "grant", None)
    if store.read(binding.locator, "grant") is not None:
        raise VerificationError("STORE_UNAVAILABLE")


def record_fixture_grant(engine, bound: Binding, *, verified_subject, scopes, expires_at, credential, vault,
                         previous_revision=None):
    """Internal fixture handoff. Only a higher SQLite revision can replace a different stored credential."""
    if (verified_subject != bound.external or not isinstance(credential, str) or not credential
            or not isinstance(expires_at, datetime) or expires_at.tzinfo is None
            or not isinstance(scopes, (list, tuple)) or not all(isinstance(v, str) and v for v in scopes)
            or (previous_revision is not None and (type(previous_revision) is not int
                or not 0 < previous_revision < bound.revision))):
        raise VerificationError("GRANT_BINDING_MISMATCH")
    record = json.dumps({"binding": asdict(bound), "verified_subject": verified_subject, "scopes": sorted(set(scopes)),
                         "expires_at": expires_at.isoformat(), "credential": credential}, sort_keys=True)
    # Serialize against link/rotate/revoke operations using the existing SQLite writer. No secret is written to SQLite.
    with write_transaction(engine) as conn:
        row = _row(conn, bound.account, bound.connection)
        if _binding(row) != bound or row["auth_state"] != "MOCK_GRANTED":
            raise VerificationError("GRANT_BINDING_MISMATCH")
        saved = vault.read(bound.locator, "grant")
        if saved is not None and saved != record:
            raise VerificationError("GRANT_REVISION_CONFLICT")
        if saved is None:
            vault.write(bound.locator, "grant", record)
        if vault.read(bound.locator, "grant") != record:
            raise VerificationError("STORE_UNAVAILABLE")
        if previous_revision is not None:
            _forget(vault, replace(bound, revision=previous_revision))


def forget_retired_fixture_grant(engine, bound: Binding, *, vault):
    """Purge exactly the obsolete revision, including after interrupted local secret deletion."""
    with write_transaction(engine) as conn:
        row = _row(conn, bound.account, bound.connection)
        current = _binding(row)
        if replace(current, revision=bound.revision) != bound or bound.revision >= current.revision:
            raise VerificationError("GRANT_BINDING_MISMATCH")
        _forget(vault, bound)


def rotate_fixture_credential(engine, bound: Binding, *, previous, renewed, expires_at, vault):
    """Compare and swap a rotated fixture credential while keeping the exact grant and scopes."""
    if (not all(isinstance(v, str) and v for v in (previous, renewed)) or not isinstance(expires_at, datetime)
            or expires_at.tzinfo is None):
        raise VerificationError("GRANT_BINDING_MISMATCH")
    with write_transaction(engine) as conn:
        row = _row(conn, bound.account, bound.connection)
        if _binding(row) != bound or row["auth_state"] != "MOCK_GRANTED":
            raise VerificationError("GRANT_BINDING_MISMATCH")
        stored = vault.read(bound.locator, "grant")
        state = _record_status(row, stored, utcnow())["state"]
        if state not in ("CACHED_UNVERIFIED", "EXPIRED"):
            raise VerificationError("GRANT_BINDING_MISMATCH")
        data = json.loads(stored)
        actual = data["credential"].encode("utf-8")
        if not hmac.compare_digest(actual, previous.encode("utf-8")):
            if hmac.compare_digest(actual, renewed.encode("utf-8")) and data["expires_at"] == expires_at.isoformat():
                return
            raise VerificationError("GRANT_REVISION_CONFLICT")
        data.update(credential=renewed, expires_at=expires_at.isoformat())
        record = json.dumps(data, sort_keys=True)
        vault.write(bound.locator, "grant", record)
        if vault.read(bound.locator, "grant") != record:
            raise VerificationError("STORE_UNAVAILABLE")
