from __future__ import annotations

import json
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, Literal, get_args, get_origin

import tomli_w
from click import group
from cyclopts import App, CycloptsError, Parameter
from loguru import logger
from pydantic import TypeAdapter, ValidationError
from rich.json import JSON
from rich.syntax import Syntax

from remora.models._base import rgetattr
from remora_cli.config import (
    Config,
    _accepted_values,
    get_config_path,
    load_config,
    save_config,
    validate_config,
)
from remora_cli.parameters.groups import Groups
from remora_cli.ui.rich import Console, smart_print
from remora_cli.ui.table import dict_to_table

app = App(
    name="config",
    help="Manage configuration options.",
    group=Groups.SUBCOMMANDS,
)


class Panel(StrEnum):
    INTERACTIVE = "Interactive"


@app.command
def init(
    *,
    force: Annotated[
        bool,
        Parameter(
            help="Overwrite existing configuration file if it exists.",
            short_alias=True,
        ),
    ] = False,
):
    """Initialize default configuration file."""

    config_path = get_config_path()
    if config_path.is_file() and not force:
        logger.warning(
            f"Configuration file already exists at {config_path}. Use --force to overwrite."
        )
        return

    config = Config.defaults()
    save_config(config)

    logger.success(f"Successfully initialized configuration at {config_path}")


@app.command
def path():
    """Show configuration file path."""
    print(get_config_path())


@app.command
def show(
    *,
    format: Annotated[
        Literal["table", "json", "toml"] | None,
        Parameter(
            help="Output format of configuration.",
            short_alias=True,
        ),
    ] = None,
):
    """Show current configuration."""

    console = Console()
    sel_format = format
    if not format:
        sel_format = "table" if console.is_terminal else "json"

    config = load_config()
    data = config.model_dump(mode="json", exclude_none=True)

    if sel_format == "json":
        json_str = json.dumps(data, indent=2)

        if console.is_terminal:
            smart_print(JSON(json_str))
        else:
            print(json_str)

    elif sel_format == "toml":
        toml_str = tomli_w.dumps(data)

        if console.is_terminal:
            syntax = Syntax(toml_str, "toml", line_numbers=True)
            smart_print(syntax)
        else:
            print(toml_str)

    elif sel_format == "table":
        table = dict_to_table(data)

        if console.is_terminal:
            smart_print(table)
        else:
            console.print(table)


def _field_annotation(key: str) -> tuple[list[str], Any]:
    """Return the key path and model field annotation."""
    parts = key.split(".")
    if len(parts) < 2:
        raise CycloptsError(
            f"Invalid config key '{key}'. Use the form 'section.option'."
        )

    model: Any = Config
    annotation: Any = None
    for part in parts:
        fields = getattr(model, "model_fields", None)
        if fields is None or part not in fields:
            raise CycloptsError(f"Unknown config key '{key}'.")

        annotation = fields[part].annotation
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

    return parts, annotation


def _parse_value(annotation: Any, raw: str) -> Any:
    """Parse a CLI string into the type of a config field."""
    adapter = TypeAdapter(annotation)
    first_error: ValidationError | None = None
    try:
        return adapter.validate_python(raw)
    except ValidationError as exc:
        first_error = exc

    try:
        return adapter.validate_python([part.strip() for part in raw.split(",")])
    except ValidationError:
        pass

    stripped = raw.strip()
    if stripped.startswith(("[", "{")):
        try:
            return adapter.validate_python(json.loads(stripped))
        except (ValueError, ValidationError):
            pass

    msg = first_error.errors()[0]["msg"] if first_error else "Invalid value"
    raise CycloptsError(f"Invalid value '{raw}': {msg}")


@app.command(name="set", group=Panel.INTERACTIVE)
def set_value(key: str, value: str):
    """Set a configuration value.

    Use dotted keys like 'download.concurrency' or 'network.impersonate'.
    """
    parts, annotation = _field_annotation(key)
    parsed = _parse_value(annotation, value)

    config = load_config()
    data = config.model_dump(mode="json", exclude_none=True)
    target = data
    for part in parts[:-1]:
        child = target.get(part)
        if not isinstance(child, dict):
            child = {}
            target[part] = child
        target = child
    target[parts[-1]] = parsed

    try:
        config = validate_config(data)
    except ValidationError as exc:
        for error in exc.errors():
            loc = error["loc"]
            field = ".".join(str(part) for part in loc)
            msg = error["msg"]
            accepted = _accepted_values(loc)
            if accepted and not all(item in msg for item in accepted):
                msg = f"{msg}. Accepted values: {', '.join(accepted)}"
            logger.error("Invalid config value at '{}': {}", field, msg)
        raise CycloptsError(f"Could not set '{key}' to '{value}'.") from exc

    save_config(config)
    logger.success(f"Set {key} = {value}")


@app.command(name="get", group=Panel.INTERACTIVE)
def get_value(key: str):
    """Get a configuration value."""
    _field_annotation(key)
    value = rgetattr(load_config(), key)

    if value is None:
        print()
    elif isinstance(value, bool):
        print("true" if value else "false")
    elif isinstance(value, tuple):
        print(",".join(str(item) for item in value))
    elif isinstance(value, (str, int, float, Path)):
        print(value)
    elif hasattr(value, "model_dump"):
        print(json.dumps(value.model_dump(mode="json")))
    else:
        print(json.dumps(value, default=str))


@app.command(name="unset", group=Panel.INTERACTIVE)
def unset_value(key: str):
    """Reset a configuration value to its default."""
    parts, _ = _field_annotation(key)
    config = load_config()
    data = config.model_dump(mode="json", exclude_none=True)
    target = data
    for part in parts[:-1]:
        child = target.get(part)
        if not isinstance(child, dict):
            logger.warning("Config key '{}' is not set.", key)
            return
        target = child

    if parts[-1] not in target:
        logger.warning("Config key '{}' is not set.", key)
        return

    del target[parts[-1]]
    config = validate_config(data)
    save_config(config)
    logger.success(f"Unset {key}")
