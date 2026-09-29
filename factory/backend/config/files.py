"""Load configuration layers from TOML files in configs/.

The files are the seed and the human-editable defaults. Once loaded, each
version is stored in the database, and jobs only ever use database versions.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from factory.backend.config.models import validate_layer_keys

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


@dataclass(frozen=True)
class AccountFile:
    slug: str
    payload: dict[str, Any]
    path: Path


def _read_toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as handle:
        return tomllib.load(handle)


def load_global_layer(configs_dir: Path) -> dict[str, Any]:
    path = configs_dir / "global.toml"
    payload = _read_toml(path) if path.is_file() else {}
    validate_layer_keys(payload)
    return payload


def load_account_files(configs_dir: Path) -> list[AccountFile]:
    accounts: list[AccountFile] = []
    for path in sorted((configs_dir / "accounts").glob("*.toml")):
        data = _read_toml(path)
        slug = data.get("slug")
        if not isinstance(slug, str) or not SLUG_RE.match(slug):
            raise ValueError(f"{path.name}: 'slug' must match {SLUG_RE.pattern}")
        extra = set(data) - {"slug", "config"}
        if extra:
            raise ValueError(f"{path.name}: unexpected top-level keys {sorted(extra)}")
        payload = data.get("config", {})
        validate_layer_keys(payload)
        accounts.append(AccountFile(slug=slug, payload=payload, path=path))
    return accounts
