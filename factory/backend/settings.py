"""Application settings.

Paths are derived from the project root so the factory never depends on the
current working directory, the system PATH or administrator rights.
Override any field with an environment variable prefixed ``FACTORY_`` or a
``.env`` file in the project root (git-ignored).
"""

from __future__ import annotations

import ipaddress
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def find_project_root(start: Path | None = None) -> Path:
    """Return the nearest directory above ``start`` that contains pyproject.toml."""
    here = (start or Path(__file__)).resolve()
    for candidate in [here, *here.parents]:
        if (candidate / "pyproject.toml").is_file() and (candidate / "factory").is_dir():
            return candidate
    raise RuntimeError(f"Project root not found above {here}")


PROJECT_ROOT = find_project_root()

# Places FFmpeg is looked for, in order, when ffmpeg_dir is not set explicitly.
# The Desktop build is the copy found by the Phase 1 audit (AN-3).
DEFAULT_FFMPEG_CANDIDATES: tuple[Path, ...] = (
    PROJECT_ROOT / "tools" / "ffmpeg" / "bin",
    Path.home() / "Desktop" / "ffmpeg-9.0.2-essentials_build" / "ffmpeg-9.0.2-essentials_build" / "bin",
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FACTORY_",
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    project_root: Path = PROJECT_ROOT
    data_dir: Path = PROJECT_ROOT / "data"
    configs_dir: Path = PROJECT_ROOT / "configs"
    ffmpeg_dir: Path | None = None

    host: str = "127.0.0.1"
    port: int = 8000
    ui_dev_port: int = 5173

    # Disk thresholds in GB (report section AA).
    disk_warning_gb: float = 60.0
    disk_critical_gb: float = 25.0

    log_level: str = Field(default="INFO", pattern="^(DEBUG|INFO|WARNING|ERROR)$")

    @field_validator("host")
    @classmethod
    def _loopback_only(cls, value: str) -> str:
        # Spec §7 and §145: no network exposure until auth, CSRF, TLS and rate limits exist.
        if value == "localhost":
            return value
        try:
            if ipaddress.ip_address(value).is_loopback:
                return value
        except ValueError:
            pass
        raise ValueError(
            f"host={value!r} is not a loopback address. Network exposure is disabled "
            "until authentication, CSRF protection and TLS are implemented (spec §145)."
        )

    # Derived paths -------------------------------------------------------
    @property
    def db_path(self) -> Path:
        return self.data_dir / "db" / "factory.sqlite3"

    @property
    def db_url(self) -> str:
        return f"sqlite:///{self.db_path.as_posix()}"

    @property
    def temp_dir(self) -> Path:
        return self.data_dir / "temp"

    @property
    def output_dir(self) -> Path:
        return self.data_dir / "output"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def telemetry_dir(self) -> Path:
        return self.data_dir / "telemetry"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    def data_dirs(self) -> list[Path]:
        return [
            self.db_path.parent,
            self.temp_dir,
            self.output_dir,
            self.logs_dir,
            self.telemetry_dir,
            self.backups_dir,
        ]

    def ensure_dirs(self) -> None:
        for path in self.data_dirs():
            path.mkdir(parents=True, exist_ok=True)

    def ffmpeg_candidates(self) -> list[Path]:
        if self.ffmpeg_dir is not None:
            return [self.ffmpeg_dir]
        return list(DEFAULT_FFMPEG_CANDIDATES)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
