from __future__ import annotations

import tomllib
from functools import cache
from pathlib import Path
from typing import Annotated, Any, Literal, get_args, get_origin

import tomli_w
from loguru import logger
from pydantic import Field, ValidationError
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    TomlConfigSettingsSource,
)

from remora import NetworkOptions as RemoraNetworkOptions
from remora.cookies import BrowserName
from remora.models import Cookies, DownloadOptions
from remora.path import get_config_dir

__all__ = [
    "Config",
    "get_config_path",
    "load_config",
    "save_config",
    "set_config_override",
]

_config_override: Path | bool = True


def set_config_override(state: Path | bool) -> None:
    """Set configuration path override or disable state."""
    global _config_override
    _config_override = state


def get_config_path() -> Path:
    """Get path to the configuration TOML file."""
    if isinstance(_config_override, Path):
        return _config_override
    else:
        return get_config_dir() / "config.toml"


class NetworkOptions(RemoraNetworkOptions):
    """CLI configuration network options."""

    cookies: Cookies | BrowserName | Path | None = None  # ty: ignore[incompatible-attribute-override]


class Config(BaseSettings):
    """CLI configuration model."""

    download: DownloadOptions = Field(default_factory=DownloadOptions)
    network: NetworkOptions = Field(default_factory=NetworkOptions)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Load settings only from init data and the configured TOML file."""
        return (
            init_settings,
            TomlConfigSettingsSource(
                settings_cls,
                toml_file=None if _config_override == False else get_config_path(),
            ),
        )

    @classmethod
    def defaults(cls) -> Config:
        """Return configuration with default values, without reading the file."""
        return cls.model_construct()


class _DataConfig(Config):
    """Config model that only validates passed data."""

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (init_settings,)


def validate_config(data: dict[str, Any]) -> Config:
    """Validate configuration data without reading the config file."""
    return _DataConfig.model_validate(data)


def _collect_literals(annotation: Any) -> list[str]:
    """Collect the string values of any Literal inside an annotation."""
    if get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    if get_origin(annotation) is Literal:
        return [str(arg) for arg in get_args(annotation)]
    values: list[str] = []
    for arg in get_args(annotation):
        values.extend(_collect_literals(arg))
    return values


def _accepted_values(loc: tuple[Any, ...]) -> list[str]:
    """Return the allowed literal values for the field at `loc`."""
    model: Any = Config
    annotation: Any = None

    for key in loc:
        fields = getattr(model, "model_fields", None)
        if not isinstance(key, str) or fields is None or key not in fields:
            return []

        annotation = fields[key].annotation
        nested = annotation

        while get_origin(nested) is Annotated:
            nested = get_args(nested)[0]
        if hasattr(nested, "model_fields"):
            model = nested
        else:
            model = next(
                (arg for arg in get_args(nested) if hasattr(arg, "model_fields")),
                None,
            )
    return list(dict.fromkeys(_collect_literals(annotation)))


def _invalidate_field(data: dict[str, Any], loc: tuple[Any, ...]) -> None:
    """Set an invalid field to None so the rest of the config stays usable."""
    if not loc:
        return

    target: Any = data
    for key in loc[:-1]:
        if not isinstance(target, dict) or key not in target:
            return
        target = target[key]

    if isinstance(target, dict):
        target[loc[-1]] = None


@cache
def load_config() -> Config:
    """Load configuration from disk, returning default config if missing or invalid."""
    if _config_override is False:
        return Config.defaults()

    path = get_config_path()
    if not path.is_file():
        return Config.defaults()

    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError) as exc:
        logger.warning("Could not read config file '{}': {}", path, exc)
        return Config.defaults()

    try:
        config = Config(**raw)
    except ValidationError as exc:
        for error in exc.errors():
            loc = error["loc"]
            field = ".".join(str(part) for part in loc)

            msg = error["msg"]
            accepted = _accepted_values(loc)

            if accepted and not all(value in msg for value in accepted):
                msg = f"{msg}. Accepted values: {', '.join(accepted)}"

            logger.warning("Invalid config value at '{}': {}", field, msg)
            _invalidate_field(raw, loc)
        try:
            config = Config(**raw)
        except (OSError, ValueError, TypeError):
            config = Config.defaults()

    return config


def save_config(config: Config) -> None:
    """Save configuration to disk."""
    path = get_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    data = config.model_dump(mode="json", exclude_none=True)
    path.write_text(tomli_w.dumps(data), encoding="utf-8")

    load_config.cache_clear()  # Clear outdated config
