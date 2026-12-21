"""ProviderRegistry: configured provider instances by ID (spec §45, DECISIONS FA-CHAT).

Instances come from configs/ai_routing.toml ([providers.<id>]). The registry
only builds and hands out instances; it knows nothing about roles, prices
or budgets. Tests build one from explicit instances.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Generic, Protocol, TypeVar

from factory.backend.ai.contract import ChatModelProvider
from factory.backend.ai.mock import MockAIProvider
from factory.backend.ai.providers import AnyModelProvider
from factory.backend.ai.roles import DEFAULT_ENV_VAR, ProviderConfig, RoutingError, RoutingFile
from factory.backend.settings import Settings


class UnknownProvider(LookupError):
    pass


class NamedInstance(Protocol):
    @property
    def instance_id(self) -> str: ...


Provider = TypeVar("Provider", bound=NamedInstance)


class ProviderRegistry(Generic[Provider]):
    def __init__(self, instances: Iterable[Provider]) -> None:
        self._instances: dict[str, Provider] = {}
        for instance in instances:
            if instance.instance_id in self._instances:
                raise ValueError(f"provider instance {instance.instance_id!r} registered twice")
            self._instances[instance.instance_id] = instance

    def get(self, provider_id: str) -> Provider:
        try:
            return self._instances[provider_id]
        except KeyError:
            raise UnknownProvider(f"no provider instance called {provider_id!r}") from None

    def ids(self) -> list[str]:
        return sorted(self._instances)

    @classmethod
    def from_config(cls, settings: Settings, routing: RoutingFile) -> ProviderRegistry[ChatModelProvider]:
        """Every configured instance, except the mock unless ``ai_mock_enabled`` (its answers are canned)."""
        return ProviderRegistry(_build(settings, p) for p in routing.providers.values() if available(settings, p))


def available(settings: Settings, cfg: ProviderConfig) -> bool:
    return cfg.kind != "mock" or settings.ai_mock_enabled


def _build(settings: Settings, cfg: ProviderConfig) -> ChatModelProvider:
    if cfg.kind == "mock":
        return MockAIProvider(cfg.id, label=cfg.label, paid=cfg.paid)
    if cfg.kind == "openai_compatible":
        base_url = getattr(settings, str(cfg.options.get("base_url_setting", "")), None)
        if not isinstance(base_url, str) or not base_url.startswith("https://"):
            raise ValueError(f"provider {cfg.id!r}: base_url_setting must name an https URL setting")
        # The default variable belongs to the gateway instance only; any other instance names its own.
        env_var = cfg.options.get("env_var", DEFAULT_ENV_VAR if cfg.id == "anymodel" else None)
        if not isinstance(env_var, str) or not env_var:
            raise RoutingError(f"provider {cfg.id!r}: set env_var (only the 'anymodel' instance has a default)")
        return AnyModelProvider(base_url, instance_id=cfg.id, label=cfg.label, paid=cfg.paid, env_var=env_var)
    raise ValueError(f"provider {cfg.id!r}: unknown kind {cfg.kind!r}")
