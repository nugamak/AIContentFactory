"""Asynchronous, single-dispatch media provider boundary. Never retries creation."""
from __future__ import annotations

import json
from pathlib import Path
import re
from time import monotonic
from typing import Protocol

import httpx

from factory.backend.core.money import Money
from factory.backend.creative import replicate_result as result


class MediaGenerationProvider(Protocol):
    provider: str
    model: str
    estimate: Money

    def inputs(self, prompt: str, ratio: str) -> dict: ...
    def create(self, inputs: dict, token: str) -> str: ...
    def receive(self, prediction: str, inputs: dict, prompt_hash: str, path: Path, probe: Path) -> dict: ...


class ReplicateWan:
    provider = "replicate"
    model = "wan-video/wan-2.2-t2v-fast"
    estimate = Money(50_000, "USD")

    def inputs(self, prompt: str, ratio: str) -> dict:
        if ratio not in ("9:16", "16:9") or not prompt.strip():
            raise result.ResultError("PREDICTION_UNSUPPORTED_SHOT")
        return {"prompt": prompt, "aspect_ratio": ratio, "go_fast": True, "resolution": "480p",
                "num_frames": 81, "frames_per_second": 16, "sample_shift": 12,
                # The provider defaults to a 30 fps interpolation pass. Keep the 81 source frames.
                "interpolate_output": False, "optimize_prompt": False, "disable_safety_checker": False}

    def create(self, inputs: dict, token: str) -> str:
        # No Prefer:wait, automatic redirects, inherited proxies, request logging or retries.
        url = f"https://api.replicate.com/v1/models/{self.model}/predictions"
        try:
            with httpx.HTTPTransport(retries=0, trust_env=False) as transport:
                record = json.loads(result._read(transport, url, 512 * 1024, monotonic() + 30,
                                                 token=token, create={"input": inputs}))
            if (isinstance(record, dict) and record.get("model") == self.model
                    and isinstance(record.get("id"), str) and re.fullmatch(r"[a-z0-9]{1,64}", record["id"])):
                return record["id"]
        except (result.ResultError, httpx.HTTPError, httpx.InvalidURL, ValueError, RecursionError, OSError, UnicodeError):
            pass
        raise result.ResultError("PREDICTION_DISPATCH_UNKNOWN")

    def receive(self, prediction, inputs, prompt_hash, path, probe):
        return result.fetch(prediction, self.model, path, probe, expected_prompt_sha256=prompt_hash,
                            expected_input=inputs)
