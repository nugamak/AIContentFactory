"""Structured logging with secret redaction (spec §123).

Every log record is JSON in data/logs/factory.jsonl and readable text on the
console. Values of keys that look like credentials are masked, and strings
that look like bearer tokens or API keys are masked wherever they appear.
"""

from __future__ import annotations

import logging
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import structlog

REDACTED = "***REDACTED***"

_SECRET_KEY_RE = re.compile(
    r"(pass(word)?|secret|token|api[_-]?key|authorization|cookie|credential|private[_-]?key|client[_-]?secret)",
    re.IGNORECASE,
)
_SECRET_VALUE_RES = (
    # URLs in transport errors and stringified key/value pairs inside exception text.
    re.compile(r"(?i)[?&](?:access_token|refresh_token|id_token|token|key|api[_-]?key|client_secret|code|code_verifier|signature|sig)=[^&\s#]+"),
    re.compile(r"""(?i)\b(?:access_token|refresh_token|id_token|api[_-]?key|client_secret|code_verifier|password|authorization|cookie)\b["']?\s*[:=]\s*[^\r\n]+"""),
    re.compile(r"(?i)\bbearer\s+[a-z0-9._~+/=-]{8,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),          # OpenAI-style keys
    re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}"),      # Anthropic-style keys
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),          # Google API keys
    re.compile(r"\bya29\.[0-9A-Za-z._-]{20,}"),       # Google OAuth access tokens
)


def _redact_value(value: Any) -> Any:
    if isinstance(value, str):
        for pattern in _SECRET_VALUE_RES:
            value = pattern.sub(REDACTED, value)
        return value
    if isinstance(value, dict):
        return {k: (REDACTED if _SECRET_KEY_RE.search(str(k)) else _redact_value(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(_redact_value(v) for v in value)
    return value


def redact_secrets(_logger: Any, _method: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    """structlog processor: mask secret-looking keys and values."""
    return _redact_value(event_dict)


_configured = False


def configure_logging(logs_dir: Path | None = None, level: str = "INFO", *, filename: str = "factory.jsonl") -> None:
    """Each process writes its own file: rotation cannot rename a file another process holds open."""
    global _configured
    shared = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.format_exc_info,
        redact_secrets,
    ]

    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(level)

    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            processor=structlog.dev.ConsoleRenderer(colors=False),
            foreign_pre_chain=shared,
        )
    )
    root.addHandler(console)

    if logs_dir is not None:
        logs_dir.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            logs_dir / filename, maxBytes=20 * 1024 * 1024, backupCount=5, encoding="utf-8"
        )
        file_handler.setFormatter(
            structlog.stdlib.ProcessorFormatter(
                processor=structlog.processors.JSONRenderer(ensure_ascii=False),
                foreign_pre_chain=shared,
            )
        )
        root.addHandler(file_handler)

    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
    _configured = True


class _LazyLogger:
    """Module-level logger that configures logging on first use, not at import.

    Importing a module must not change logging for the process that imports it
    (e.g. `factory doctor`); a worker configures its own file first.
    """

    def __init__(self, name: str | None) -> None:
        self._name = name
        self._logger: Any = None

    def __getattr__(self, attr: str) -> Any:
        if self._logger is None:
            if not _configured:
                configure_logging()
            self._logger = structlog.get_logger(self._name)
        return getattr(self._logger, attr)


def get_logger(name: str | None = None) -> Any:
    return _LazyLogger(name)
