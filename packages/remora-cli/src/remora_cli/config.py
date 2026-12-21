from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Annotated, Literal

import tomli_w
from pydantic import AfterValidator, Field

from remora.models import (
    DownloadOptions,
    ImpersonateClient,
    validate_impersonate_target,
)
from remora.models._base import RemoraModel
from remora.path import get_config_dir

__all__ = [
    "Config",
    "NetworkConfig",
    "get_config_path",
    "load_config",
    "save_config",
    "set_config_override",
]

_config_override: Path | Literal[False] | None = None


def set_config_override(path: Path | Literal[False] | None) -> None:
    """Set configuration path override or disable state."""
    global _config_override
    _config_override = path


def get_config_path() -> Path:
    """Get path to the configuration TOML file."""
    if isinstance(_config_override, Path):
        return _config_override
    return get_config_dir() / "config.toml"


class NetworkConfig(RemoraModel):
    """CLI network configuration model."""

    proxy: str | None = None
    cookies: str | Path | None = None
    impersonate: Annotated[
        ImpersonateClient | str | None,
        AfterValidator(lambda v: validate_impersonate_target(v) if v else None),
    ] = None


class Config(RemoraModel):
    """CLI configuration model."""

    download: DownloadOptions = Field(default_factory=DownloadOptions)
    network: NetworkConfig = Field(default_factory=NetworkConfig)


def load_config() -> Config:
    """Load configuration from disk, returning default config if missing or invalid."""
    if _config_override is False:
        return Config()

    path = get_config_path()
    if not path.is_file():
        return Config()

    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        return Config.model_validate(data)
    except (OSError, ValueError, TypeError):
        # If config is corrupted or invalid, fallback to default
        return Config()


def save_config(config: Config) -> None:
    """Save configuration to disk."""
    path = get_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = config.model_dump(mode="json", exclude_none=True)
    path.write_text(tomli_w.dumps(data), encoding="utf-8")
