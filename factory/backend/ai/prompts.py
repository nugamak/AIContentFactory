"""Factory-owned prompt templates, versioned in the repository (spec §48, DECISIONS FA-PROMPT).

Templates live in configs/prompts/<id>.toml with an explicit ``version``.
There is no prompt database and no prompt editor. Every AI call records the
template id, its version and the sha256 of the exact text that was sent.

Untrusted text (titles, descriptions, ...) is only ever inserted as JSON
data into a marked slot; it never becomes part of the instructions.
"""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from factory.backend.ai.contract import ChatMessage
from factory.backend.core.ids import sha256_hex

PROMPTS_DIR = "prompts"
PROMPT_ID_RE = re.compile(r"^[a-z][a-z0-9_.-]{0,63}$")
SLOT_RE = re.compile(r"\{([a-z_]+)\}")


class PromptError(ValueError):
    pass


@dataclass(frozen=True)
class PromptTemplate:
    id: str
    version: int
    schema: str
    system: str
    user: str

    @property
    def slots(self) -> frozenset[str]:
        return frozenset(SLOT_RE.findall(self.user))

    def render(self, data: dict[str, Any]) -> RenderedPrompt:
        """Fill every slot with JSON; a missing or extra slot is an error, never a silent blank."""
        if set(data) != self.slots:
            raise PromptError(f"{self.id} v{self.version} needs slots {sorted(self.slots)}, got {sorted(data)}")
        encoded = {name: json.dumps(value, ensure_ascii=False, sort_keys=True) for name, value in data.items()}
        # One pass over the template only: inserted data is never scanned for slots again.
        user = SLOT_RE.sub(lambda m: encoded[m.group(1)], self.user)
        messages = (ChatMessage("system", self.system.strip()), ChatMessage("user", user.strip()))
        sent = "\n\n".join(f"[{m.role}]\n{m.content}" for m in messages)
        return RenderedPrompt(self, messages, sha256_hex(sent))


@dataclass(frozen=True)
class RenderedPrompt:
    template: PromptTemplate
    messages: tuple[ChatMessage, ...]
    sha256: str                                   # of exactly what was sent


def load_prompt(configs_dir: Path, prompt_id: str) -> PromptTemplate:
    if not PROMPT_ID_RE.fullmatch(prompt_id):
        raise PromptError(f"not a prompt id: {prompt_id!r}")
    path = configs_dir / PROMPTS_DIR / f"{prompt_id}.toml"
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise PromptError(f"no prompt {prompt_id!r} in {PROMPTS_DIR}/") from exc
    if data.get("id") != prompt_id:
        raise PromptError(f"{path.name}: id must be {prompt_id!r}")
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise PromptError(f"{path.name}: version must be a positive integer")
    for key in ("schema", "system", "user"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise PromptError(f"{path.name}: {key} is required")
    return PromptTemplate(prompt_id, version, data["schema"], data["system"], data["user"])
