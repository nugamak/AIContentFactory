"""Personal publishing templates. Scheduled jobs keep a snapshot of the applied fields."""
from sqlalchemy import select

from factory.backend.core.ids import new_ulid
from factory.backend.database.base import write_transaction
from factory.backend.review.service import ReviewError
from factory.backend.services import social_providers as providers
from factory.backend.services.social_tables import templates


def _find(conn, account, key):
    row = conn.execute(select(templates).where(
        templates.c.account_id == account, templates.c.id == key)).mappings().one_or_none()
    if row is None:
        raise ReviewError("SOCIAL_TEMPLATE_NOT_FOUND", "The template was not found in this account.", 404)
    return row


def _conflict():
    raise ReviewError("SOCIAL_TEMPLATE_CONFLICT", "The saved template changed or its name is in use.")


def save(engine, account, body):
    name = body["name"].strip()
    values = {"name": name, "platform": body["platform"], "text": body["text"], "settings": body.get("settings", {})}
    if (not name or len(name) > 80 or not name.isprintable()
            or not providers.validate_text(values["platform"], values["text"])
            or not providers.validate_settings(values["platform"], values["settings"])):
        raise ReviewError("SOCIAL_INVALID_TEMPLATE", "Check the template name, platform, caption and settings.", 422)
    version, key = body.get("expected_version"), body.get("id")
    with write_transaction(engine) as conn:
        named = conn.execute(select(templates).where(
            templates.c.account_id == account, templates.c.platform == values["platform"],
            templates.c.name == name, templates.c.archived == 0)).mappings().one_or_none()
        if key is None:
            if version is not None:
                _conflict()
            if named is not None:
                if not named["archived"] and all(named[k] == v for k, v in values.items()):
                    return dict(named)
                _conflict()
            key = new_ulid()
            conn.execute(templates.insert().values(id=key, account_id=account, **values, version=1, archived=0))
        else:
            current = _find(conn, account, key)
            if version is None or current["archived"] or (named and named["id"] != key):
                _conflict()
            equal = all(current[k] == v for k, v in values.items())
            if equal and version in (current["version"], current["version"] - 1):
                return dict(current)
            if version != current["version"]:
                _conflict()
            conn.execute(templates.update().where(templates.c.id == key, templates.c.account_id == account)
                         .values(**values, version=version + 1))
        return dict(_find(conn, account, key))


def archive(engine, account, key, version):
    with write_transaction(engine) as conn:
        current = _find(conn, account, key)
        if current["archived"] and version in (current["version"], current["version"] - 1):
            return dict(current)
        if current["version"] != version:
            _conflict()
        conn.execute(templates.update().where(templates.c.id == key, templates.c.account_id == account)
                     .values(archived=1, version=version + 1))
        return dict(_find(conn, account, key))
