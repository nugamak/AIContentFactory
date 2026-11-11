"""Read-only finalize preflight. No model loading, network, writes or open write transaction."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from factory.backend.asr.config import load_asr_config
from factory.backend.asr.device import PROBE_STATE_KEY, parse_probe, pin_at_finalize
from factory.backend.asr.frozen import RUN_SCHEMA, SNAPSHOT_KEY, freeze
from factory.backend.asr.models import ModelInvalid, ModelNotPinned, ModelNotPrepared, validate_local_model
from factory.backend.asr.snapshot import pin_of
from factory.backend.core.ids import hash_payload
from factory.backend.database.models import Account, SystemState
from factory.backend.pipeline.select import selection_snapshot
from factory.backend.selection.config import load_selection_config
from factory.backend.services.config_service import ConfigServiceError, resolve_for_account
from factory.backend.settings import Settings


class ActivationError(ValueError):
    def __init__(self, code: str, message: str, status: int = 503):
        super().__init__(message)
        self.code, self.status = code, status


def snapshot_for_new_run(engine: Engine, settings: Settings, account_id: str, now: datetime) -> dict[str, Any]:
    try:
        with Session(engine) as session:
            account = session.get(Account, account_id)
            if account is None:
                raise ActivationError("ACCOUNT_NOT_FOUND", "The account does not exist.", 404)
            _, resolved = resolve_for_account(session, account.slug, include_active_overrides=False, now=now)
            probe_value = session.scalar(select(SystemState.value).where(SystemState.key == PROBE_STATE_KEY))
        config = load_asr_config(settings.configs_dir / "asr.toml")
        selection = load_selection_config(settings.configs_dir / "selection.toml")
    except ActivationError:
        raise
    except (OSError, ValueError, ConfigServiceError):
        raise ActivationError("RUN_CONFIG_INVALID", "The local processing configuration is not ready.") from None
    name, profile = pin_at_finalize(config, gpu_enabled=settings.gpu_enabled, probe=parse_probe(probe_value), now=now)
    try:
        validate_local_model(profile.model, config.models[profile.model], settings.asr_models_dir)
    except ModelNotPinned:
        raise ActivationError("MODEL_NOT_PINNED", "The selected local ASR model has no complete pin.") from None
    except ModelNotPrepared:
        raise ActivationError("MODEL_NOT_PREPARED", "Prepare the selected local ASR model before starting.") from None
    except (ModelInvalid, OSError):
        raise ActivationError("MODEL_INVALID", "The selected local ASR model failed integrity verification.") from None
    pin = pin_of(name, profile)
    # Opaque compatibility metadata, not a rendering preset registry. S2-EDITDOC-16
    # keeps captions off; actual style/font resolution remains a separate S2.3 task.
    captions = {"subtitles": resolved.config.subtitles.model_dump(mode="json"),
                "font": resolved.config.branding.font}
    captions_sha = hash_payload(captions)
    return {"schema": RUN_SCHEMA, "ranking_mode": "DETERMINISTIC", "framing_policy": "FIT_BLUR",
            "language": None, "asr": {**pin, "requested": dict(pin), "history": []},
            SNAPSHOT_KEY: freeze(config), "selection": selection_snapshot(selection),
            "caption_preset_ref": captions_sha,
            "caption_preferences": {"schema": 1, "payload": captions, "sha256": captions_sha},
            "config_provenance": {"scope": "GLOBAL_ACCOUNT", "config_hash": resolved.config_hash,
                                  "snapshot_hash": resolved.snapshot_hash, "sources": resolved.sources,
                                  "account_language": resolved.config.account.language}}
