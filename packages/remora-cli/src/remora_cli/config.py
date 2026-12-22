from __future__ import annotations

import tomllib
from functools import cache
from pathlib import Path
from typing import Annotated, Any, Literal, get_args, get_origin

import tomli_w
from loguru import logger
from pydantic import BaseModel, Field, ValidationError

from remora.cookies import BrowserName
from remora.models import Cookies, DownloadOptions
from remora.models import NetworkOptions as RemoraNetworkOptions

__all__ = ["Config", "get_config_path"]


def get_config_path() -> Path:
    """Get path to the configuration TOML file."""
    from remora.path import get_config_dir

    return get_config_dir() / "config.toml"


class NetworkOptions(RemoraNetworkOptions):
    """CLI configuration network options."""

    cookies: Cookies | BrowserName | Path | None = None  # ty: ignore[incompatible-attribute-override]


class Config(BaseModel):
    """CLI configuration model."""

    download: DownloadOptions = Field(default_factory=DownloadOptions)
    network: NetworkOptions = Field(default_factory=NetworkOptions)

    @classmethod
    @cache
    def load(cls, config_file: Path | None = None) -> Config:
        """Load configuration from disk, returning default config if missing or invalid."""

        if not config_file:
            config_file = get_config_path()
            if not config_file.is_file():
                return cls()

        try:
            raw = tomllib.loads(config_file.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError) as exc:
            logger.warning("Could not read config file '{}': {}", config_file, exc)
            return cls()

        try:
            config = cls.model_validate(raw)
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
                config = cls.model_validate(raw)
            except (OSError, ValueError, TypeError, ValidationError):
                config = cls()

        return config

    def save(self) -> None:
        """Save configuration to disk."""
        path = get_config_path()
        path.parent.mkdir(parents=True, exist_ok=True)

        data = self.model_dump(mode="json", exclude_none=True)
        path.write_text(tomli_w.dumps(data), encoding="utf-8")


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
        if fields is None or key not in fields:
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
