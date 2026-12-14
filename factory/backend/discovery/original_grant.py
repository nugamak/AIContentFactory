"""Desktop-only late binding of a permitted original to a retained result."""
import json
import re
from dataclasses import dataclass

from sqlalchemy import select

from factory.backend.core.atomic import write_atomic
from factory.backend.core.ids import utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Account, DiscoveryEvent, DiscoveryProfile, DiscoveryRun, Source
from factory.backend.discovery import acquisition as files


@dataclass(frozen=True)
class Match:
    slug: str
    account: str
    profile: str
    revision: int
    run: str
    external_id: str
    name: str


def _matches(settings, now):
    return (select(Account.slug, Account.id, DiscoveryProfile.id, DiscoveryProfile.version,
                   DiscoveryRun.id, Source.external_id, DiscoveryProfile.name)
            .select_from(DiscoveryRun)
            .join(Account, Account.id == DiscoveryRun.account_id)
            .join(DiscoveryProfile, DiscoveryProfile.id == DiscoveryRun.profile_id)
            .join(DiscoveryEvent, DiscoveryEvent.run_id == DiscoveryRun.id)
            .join(Source, Source.id == DiscoveryEvent.source_id)
            .where(Account.status == "ACTIVE", DiscoveryProfile.status == "ACTIVE",
                   DiscoveryProfile.account_id == Account.id, DiscoveryRun.provider == "YOUTUBE",
                   DiscoveryRun.profile_version == DiscoveryProfile.version, DiscoveryRun.state == "COMPLETED",
                   DiscoveryRun.intent == "CLIP_SOURCE", DiscoveryEvent.status == "KEPT",
                   (DiscoveryRun.data_origin == "FIXTURE") == (settings.youtube_fixture_file is not None),
                   DiscoveryEvent.account_id == Account.id, Source.provider == "YOUTUBE",
                   Source.metadata_state == "AVAILABLE", Source.refresh_due_at > now)
            .order_by(DiscoveryRun.finished_at.desc(), Source.external_id))


def choices(engine, settings):
    seen = {}
    with engine.connect() as conn:
        for row in conn.execute(_matches(settings, utcnow())):
            match = Match(*row)
            seen.setdefault((match.account, match.profile, match.external_id), match)
    return list(seen.values())


def register(engine, settings, match: Match, origin: str, item: files.Permission):
    """Serialize desktop writers. A crash after the grant write is replayable by the next scan."""
    if (item.external_id != match.external_id or not item.review_clip
            or not files.valid_origin(settings, origin)
            or not all(re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{26}", v) for v in (match.account, match.profile))):
        raise ValueError("invalid binding")
    with write_transaction(engine) as conn:
        now = utcnow()
        rows = conn.execute(_matches(settings, now).where(
            DiscoveryRun.id == match.run, Source.external_id == match.external_id))
        if item.expires_at <= now or match not in (Match(*row) for row in rows):
            raise ValueError("expired or changed")
        root = settings.data_dir.resolve()
        path = root / "permitted-originals" / match.account / (match.profile + ".json")
        if path.resolve() != path or path.is_symlink() or path.with_suffix(".json.tmp").is_symlink():
            raise ValueError("unsafe path")
        raw = dict(version=1, account_id=match.account, profile_id=match.profile,
                   profile_version=match.revision, origin=origin, originals=[])
        existing = None
        if path.exists():
            cfg = files._mirror(settings, match.account, match.profile, match.revision)
            if not cfg or cfg.origin != origin:
                raise ValueError("different server or revision")
            raw = json.loads(path.read_bytes())
            if len(cfg.originals) != len(raw["originals"]):
                raise ValueError("ambiguous permissions")
            existing = next((p for p in cfg.originals if p.external_id == item.external_id), None)
            if existing and existing != item:
                raise ValueError("permission already pinned")
        if not existing:
            raw["originals"].append(item.model_dump(mode="json"))
            data = json.dumps(raw, ensure_ascii=False, indent=2).encode()
            if len(data) > 512_000 or len(files.Mirror.model_validate_json(data).originals) != len(raw["originals"]):
                raise ValueError("invalid or full manifest")
            path.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(path, data)
        result = files.schedule(conn, settings, match.run, now, only=match.external_id)
        if result is None:
            raise ValueError("no eligible match")
        return result
