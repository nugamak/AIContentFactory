"""Offline Shortimize video row projection. No client, storage, grants, or scoring."""
from datetime import datetime, timezone
from uuid import UUID


def _identifier(value):
    if type(value) is not str or str(UUID(value)) != value:
        raise ValueError("Expected a canonical ID")
    return value


def _utc(value):
    if type(value) is not str:
        raise ValueError("Missing or invalid event time")
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("Missing UTC offset")
    return stamp.astimezone(timezone.utc)


def observation(row, *, account, organization, linked_account, received_at, expires_at):
    """Call only with a trusted local binding and expiry. A row is never such a binding.

    Accept one documented shape. Keep only TikTok counts, with distinction between
    zero and unknown. Expiry is supplied by the caller's data agreement.
    """
    if not isinstance(row, dict) or type(account) is not str or not account.strip():
        raise ValueError("Missing local scope")
    if row.get("platform") != "tiktok":
        raise ValueError("Platform outside this trial")
    if (row.get("organisation_id") != _identifier(organization)
            or row.get("linked_account_id") != _identifier(linked_account)):
        raise ValueError("Unexpected scope")
    if any(row.get(k) is not False for k in ("removed", "private", "not_safe")):
        raise ValueError("Missing clearance or unavailable")
    updated = _utc(row.get("latest_updated_at"))
    published = _utc(row.get("uploaded_at_ts"))
    received, expires = _utc(received_at), _utc(expires_at)
    if not published <= updated <= received < expires:
        raise ValueError("Invalid timeline or expired use")
    counts = {}
    for key in ("latest_views", "latest_likes", "latest_comments"):
        n = row.get(key) if row.get("hidden_stats") is False else None
        if n is not None and (type(n) is not int or not 0 <= n < 2**53):
            raise ValueError("Unsafe count")
        counts[key] = n
    return dict(account=account, source="shortimize", platform="tiktok", organization=organization,
                linked_account=linked_account, provider_record=_identifier(row.get("ad_id")),
                published_at=published.isoformat(), observed_at=updated.isoformat(),
                received_at=received.isoformat(), expires_at=expires.isoformat(), counts=counts)


def compare(previous, current):
    """A later receipt for the same provider observation cannot extend its use."""
    scope = ("account", "source", "platform", "organization", "linked_account", "provider_record")
    if any(previous[key] != current[key] for key in scope):
        raise ValueError("Unrelated observations")
    if previous["published_at"] != current["published_at"]:
        return "CONFLICT"
    a, b = map(_utc, (previous["observed_at"], current["observed_at"]))
    if a == b:
        return "DUPLICATE" if previous["counts"] == current["counts"] else "CONFLICT"
    return "OLDER" if b < a else "NEW_OBSERVATION"
