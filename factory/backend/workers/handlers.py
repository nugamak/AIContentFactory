"""Stage name -> handler function. Later phases register real stages here."""

from __future__ import annotations

import importlib
from collections.abc import Callable

from factory.backend.workers.context import Handler

HANDLERS: dict[str, Handler] = {}


def register(stage: str) -> Callable[[Handler], Handler]:
    def decorator(fn: Handler) -> Handler:
        if stage in HANDLERS:
            raise ValueError(f"stage {stage!r} registered twice")
        HANDLERS[stage] = fn
        return fn

    return decorator


def load_handlers(*, private_upload: Handler | None = None) -> dict[str, Handler]:
    from factory.backend.discovery import jobs  # noqa: F401  (registers discovery.*)
    from factory.backend.pipeline import prepare  # noqa: F401  (registers s1.prepare; inert until activation)
    importlib.import_module("factory.backend.pipeline.transcribe")    # registers s1.transcribe; inert until activation
    importlib.import_module("factory.backend.pipeline.select")        # registers s1.select; inert until activation
    importlib.import_module("factory.backend.pipeline.rank")          # registers s1.rank; inert until activation
    importlib.import_module("factory.backend.pipeline.preview")       # registers s1.preview; inert until activation
    importlib.import_module("factory.backend.pipeline.quality")       # registers s1.quality; inert until activation
    importlib.import_module("factory.backend.avatar.service")
    importlib.import_module("factory.backend.review.render")          # registers s2.approval_render (S2.2A)
    importlib.import_module("factory.backend.services.social_hub")   # offline social publication fixtures
    importlib.import_module("factory.backend.services.social_daily")  # local daily creative jobs
    importlib.import_module("factory.backend.services.daily_assembly")
    importlib.import_module("factory.backend.services.daily_comfy")
    importlib.import_module("factory.backend.services.daily_prediction")
    importlib.import_module("factory.backend.services.media_generation")
    importlib.import_module("factory.backend.services.studio_muse")
    importlib.import_module("factory.backend.services.daily_episode")
    importlib.import_module("factory.backend.services.daily_script")
    importlib.import_module("factory.backend.services.plan_script")
    importlib.import_module("factory.backend.creative.prompt_sets")
    from factory.backend.workers import diagnostics  # noqa: F401  (registers diag.*)

    if private_upload is None:
        return HANDLERS
    from factory.backend.jobs.queue import YOUTUBE_UPLOAD_STAGE
    return {**HANDLERS, YOUTUBE_UPLOAD_STAGE: private_upload}
