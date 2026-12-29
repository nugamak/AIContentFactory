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

from pydantic import AliasChoices, Field, field_validator, model_validator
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
    # Optional observation only. The publishing and Daily workers never read this flag.
    socpublic_enabled: bool = False

    # None exposes only the bundled, offline edit profiles. Once configured, deny unlisted accounts.
    daily_edit_connections: dict[str, list[str]] | None = None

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
    openedit_manifest: Path | None = None
    avatar_model_dir: Path | None = None
    avatar_python: Path | None = None
    avatar_python_sha256: str | None = None
    avatar_espeak_bin: Path | None = None
    avatar_espeak_sha256: str | None = None
    avatar_espeak_data_root: Path | None = None
    avatar_piper_bin: Path | None = None
    avatar_piper_sha256: str | None = None
    avatar_piper_models: Path | None = None

    host: str = "127.0.0.1"
    port: int = 8000
    ui_dev_port: int = 5173

    # Disk thresholds in GB (report section AA).
    disk_warning_gb: float = 60.0
    disk_critical_gb: float = 25.0

    # S1 local source uploads (S1 plan §6). A staged upload not finalized within the TTL is refused
    # (and later swept); finalize refuses one that is closer than the margin to its TTL.
    upload_max_bytes: int = Field(default=50 * 1024**3, ge=1)
    staging_ttl_s: float = Field(default=24 * 3600.0, gt=0)
    staging_finalize_margin_s: float = Field(default=3600.0, ge=0)

    log_level: str = Field(default="INFO", pattern="^(DEBUG|INFO|WARNING|ERROR)$")

    # Queue and workers (report sections C, Q). Seconds unless named otherwise.
    lease_ttl_s: float = 60.0
    heartbeat_s: float = 10.0
    worker_poll_s: float = 2.0
    supervisor_tick_s: float = 2.0
    shutdown_grace_s: float = 30.0
    retry_base_s: float = 5.0
    retry_cap_s: float = 600.0
    cpu_workers: int = Field(default=1, ge=0, le=4)
    net_workers: int = Field(default=1, ge=0, le=2)
    meta_video_session: bool = False  # Dedicated NET scope. Never grants spend by itself.
    media_generation_enabled: bool = False  # Extra session scope, never a budget grant.
    desktop_social_mock_only: bool = False  # Narrow PUB leases to the offline Social Hub stage.
    desktop_replicate_only: bool = False  # Limits NET leases, never starts a worker.
    desktop_discovery_only: bool = False  # Session restriction, never a permission to start workers.
    pub_workers: int = Field(default=1, ge=0, le=1)
    ai_workers: int = Field(default=1, ge=0, le=2)
    gpu_enabled: bool = True
    desktop_cycle_sha: str | None = None
    comfy_local_port: int | None = Field(default=None, ge=1024, le=65535)
    worker_max_cores: int = 10          # spec §153: leave cores for the desktop

    # AI gateway (Phase 4.1). The key is never a setting: it lives in Windows
    # Credential Manager (`factory ai set-key`) or the ANYMODEL_API_KEY variable.
    anymodel_base_url: str = Field(
        default="https://anymodel.org/v1",
        validation_alias=AliasChoices("ANYMODEL_BASE_URL", "FACTORY_ANYMODEL_BASE_URL"),
        pattern=r"^https://[A-Za-z0-9.-]+(:[0-9]{1,5})?(/[A-Za-z0-9._~/-]*)?$",
    )

    # Deterministic, offline MockAIProvider (AN-7, FA-PROMPT). Off by default: its
    # answers are canned, not judgements. Tests, CI and demos switch it on.
    ai_mock_enabled: bool = False

    # Optional libx264 quality for video shots re-encoded by the local reference cut.
    reference_cut_video_crf: int | None = Field(default=None, ge=0, le=51)

    # Discovery (Phase 5). The YouTube API key is never a setting: it lives in
    # Windows Credential Manager (`factory youtube set-key`) or YOUTUBE_API_KEY.
    # A fixture file makes the YouTube provider read a local JSON dataset
    # instead of the API (tests, CI, demos); runs record data_origin FIXTURE.
    youtube_fixture_file: Path | None = None
    # Public Google Desktop OAuth client ID. Client credentials and refresh tokens live in WinVault.
    youtube_oauth_client_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9._-]{1,200}$")
    maintenance_interval_s: float = Field(default=60.0, ge=5.0, le=3600.0)

    # GPU lock (report sections S, T).
    gpu_lock_name: str = Field(default="AIContentFactory.GPU0", pattern=r"^[A-Za-z0-9._-]{1,80}$")
    gpu_heartbeat_s: float = 5.0
    gpu_stale_s: float = 30.0
    gpu_cooldown_s: float = 3.0
    gpu_vram_margin_mb: int = 512
    gpu_recovery_timeout_s: float = 60.0

    # ASR runtime safety (S1 plan §7.3 G7, §5.5 G11). PROVISIONAL values: the real ones come from the
    # AR-4 benchmark (S1.2c). The stall limit counts from the last recorded progress; the start grace
    # covers the model load before the first progress; the cap bounds any deadline a job writes.
    asr_stall_s: float = Field(default=300.0, gt=0)
    asr_startup_grace_s: float = Field(default=900.0, gt=0)
    asr_deadline_cap_s: float = Field(default=6 * 3600.0, gt=0)
    gpu_probe_timeout_s: float = Field(default=60.0, gt=0)
    gpu_probe_interval_s: float = Field(default=300.0, gt=0)
    gpu_unleasable_timeout_s: float = Field(default=600.0, gt=0)
    # s1.transcribe (DECISIONS S1.2c-B-TIMING), PROVISIONAL until AR-4 as well. The deadline a job writes is
    # floor + rtf x audio duration + the G12 wall budget (still capped by asr_deadline_cap_s). A cancelled ASR job
    # whose worker still runs after the grace is terminated (S1.2c-B-CANCEL). The CPU threads never change the
    # transcript identity (S1.2c-B-DETERMINISM).
    asr_deadline_floor_s: float = Field(default=900.0, gt=0)
    asr_deadline_rtf_gpu: float = Field(default=1.0, gt=0)
    asr_deadline_rtf_cpu: float = Field(default=2.0, gt=0)
    asr_cancel_grace_s: float = Field(default=60.0, gt=0)
    asr_cpu_threads: int = Field(default=4, ge=1, le=16)

    @model_validator(mode="after")
    def _finalize_margin_below_ttl(self) -> Settings:
        if self.staging_finalize_margin_s >= self.staging_ttl_s:
            raise ValueError("staging_finalize_margin_s must be smaller than staging_ttl_s, "
                             "or no upload could ever be finalized")
        return self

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

    @property
    def media_dir(self) -> Path:
        """Factory-owned media: <media>/<account_id>/{staging,src,runs} (S1 plan §6.4)."""
        return self.data_dir / "media"

    @property
    def asr_models_dir(self) -> Path:
        """Verified local ASR models: <models>/<role>/<revision[:12]>/ (S1 plan AR-2). Written only by prepare-model."""
        return self.data_dir / "models" / "asr"

    @property
    def locks_dir(self) -> Path:
        """Lock files for the POSIX GPU lock fallback (Windows uses a named mutex)."""
        return self.data_dir / "locks"

    def data_dirs(self) -> list[Path]:
        return [
            self.db_path.parent,
            self.temp_dir,
            self.output_dir,
            self.logs_dir,
            self.telemetry_dir,
            self.backups_dir,
            self.locks_dir,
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
