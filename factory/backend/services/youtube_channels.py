"""Local account-owned YouTube destinations. No credentials, provider calls or publication jobs."""

from sqlalchemy import ColumnElement, Connection, Engine, RowMapping, select

from factory.backend.database.base import write_transaction
from factory.backend.database.models import Account, PlatformConnection
from factory.backend.services import audit
from factory.backend.services.account_service import AccountNotFound

channels = PlatformConnection.__table__


class ChannelNotFound(LookupError):
    pass


def _account_id(conn: Connection, slug: str) -> str:
    account_id = conn.scalar(select(Account.id).where(Account.slug == slug))
    if account_id is None:
        raise AccountNotFound(f"unknown account: {slug}")
    return account_id


def _scope(account_id: str) -> ColumnElement[bool]:
    return (channels.c.account_id == account_id) & (channels.c.platform == "YOUTUBE")


def _view(row: RowMapping) -> dict:
    return {"id": row["id"], "channel_id": row["channel_id"], "selected": row["selected"],
            "authorization": "AUTH_REQUIRED"}


def _channel(conn: Connection, scope: ColumnElement[bool], connection_id: str) -> RowMapping:
    row = conn.execute(select(channels).where(scope, channels.c.id == connection_id)).mappings().one_or_none()
    if row is None:
        raise ChannelNotFound("Unknown channel connection for this account")
    return row


def list_channels(engine: Engine, slug: str) -> dict:
    with engine.connect() as conn:
        scope = _scope(_account_id(conn, slug))
        rows = conn.execute(select(channels).where(scope).order_by(channels.c.id)).mappings()
        return {"channels": [_view(row) for row in rows]}


def read_channel(engine: Engine, slug: str, connection_id: str) -> dict:
    with engine.connect() as conn:
        return _view(_channel(conn, _scope(_account_id(conn, slug)), connection_id))


def save_channel(engine: Engine, slug: str, channel_id: str) -> dict:
    with write_transaction(engine) as conn:
        account_id = _account_id(conn, slug)
        scope = _scope(account_id)
        query = select(channels).where(scope, channels.c.channel_id == channel_id)
        existing = conn.execute(query).mappings().one_or_none()
        if existing is not None:
            return _view(existing)
        first = conn.scalar(select(channels.c.id).where(scope).limit(1)) is None
        row = conn.execute(channels.insert().values(account_id=account_id, platform="YOUTUBE", channel_id=channel_id,
                                                    selected=first).returning(*channels.c)).mappings().one()
        audit.record(conn, actor="ui", action="youtube.channel.add", entity_type="PLATFORM_CONNECTION",
                     entity_id=row["id"], detail={"account_id": account_id, "selected": first})
        return _view(row)


def select_channel(engine: Engine, slug: str, connection_id: str) -> dict:
    with write_transaction(engine) as conn:
        account_id = _account_id(conn, slug)
        scope = _scope(account_id)
        row = _channel(conn, scope, connection_id)
        if row["selected"]:
            return _view(row)
        conn.execute(channels.update().where(scope, channels.c.selected.is_(True)).values(selected=False))
        selected = conn.execute(channels.update().where(scope, channels.c.id == connection_id)
                                .values(selected=True).returning(*channels.c)).mappings().one()
        audit.record(conn, actor="ui", action="youtube.channel.select", entity_type="PLATFORM_CONNECTION",
                     entity_id=connection_id, detail={"account_id": account_id})
        return _view(selected)
