from __future__ import annotations

import json
from enum import StrEnum
from typing import Annotated, Any, Literal, get_args, get_origin

import tomli_w
from cyclopts import App, CycloptsError, Parameter
from loguru import logger
from pydantic import RootModel, TypeAdapter, ValidationError
from rich.json import JSON
from rich.syntax import Syntax
from rich.text import Text

from remora.models._base import rgetattr
from remora_cli.config import Config, _accepted_values, get_config_path
from remora_cli.parameters.groups import Groups
from remora_cli.ui.rich import Console, smart_print
from remora_cli.ui.table import dict_to_table

app = App(
    name="config",
    help="Manage configuration options.",
    group=Groups.SUBCOMMANDS,
)


class Panel(StrEnum):
    HANDLER = "Handler"
    INTERACTIVE = "Interactive"


@app.command(group=Panel.HANDLER)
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

    Config().save()
    logger.success(f"Successfully initialized configuration at {config_path}")


@app.command(group=Panel.HANDLER)
def path():
    """Show configuration file path."""
    print(get_config_path())


@app.command(group=Panel.HANDLER)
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

    data = Config.load().model_dump(mode="json", exclude_none=True)

    if sel_format == "json":
        json_str = json.dumps(data, indent=2)

        if console.is_terminal:
            smart_print(JSON(json_str))
        else:
            print(json_str)

    elif sel_format == "toml":
        toml_str = tomli_w.dumps(data)

        if console.is_terminal:
            syntax = Syntax(toml_str, "toml", theme="ansi_dark")
            smart_print(syntax)
        else:
            print(toml_str)

    elif sel_format == "table":
        table = dict_to_table(data)

        if console.is_terminal:
            smart_print(table)
        else:
            console.print(table)


def _nested_value(key: str, value: Any) -> dict[str, Any]:
    """Build a nested dict for a dotted key path."""
    parts = key.split(".")
    result: dict[str, Any] = {}
    current = result
    for part in parts[:-1]:
        current = current.setdefault(part, {})
    current[parts[-1]] = value
    return result


def _changed_data(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """Return only the keys in `new` that differ from `old`."""
    changed: dict[str, Any] = {}

    for key, value in new.items():
        previous = old.get(key)

        if isinstance(value, dict) and isinstance(previous, dict):
            nested = _changed_data(previous, value)
            if nested:
                changed[key] = nested
        elif previous != value:
            changed[key] = value

    return changed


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
        if hasattr(nested, "model_fields") and not (
            isinstance(nested, type) and issubclass(nested, RootModel)
        ):
            model = nested
        else:
            model = next(
                (
                    arg
                    for arg in get_args(nested)
                    if hasattr(arg, "model_fields")
                    and not (isinstance(arg, type) and issubclass(arg, RootModel))
                ),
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


def _all_config_keys() -> list[str]:
    """Return every leaf (settable) config key as a dotted path."""
    keys: list[str] = []

    def walk(model: Any, prefix: str = "") -> None:
        for name, field in getattr(model, "model_fields", {}).items():
            annotation = field.annotation
            nested = annotation
            while get_origin(nested) is Annotated:
                nested = get_args(nested)[0]

            candidate: Any = None
            if hasattr(nested, "model_fields") and not (
                isinstance(nested, type) and issubclass(nested, RootModel)
            ):
                candidate = nested
            else:
                for arg in get_args(nested):
                    if hasattr(arg, "model_fields") and not (
                        isinstance(arg, type) and issubclass(arg, RootModel)
                    ):
                        candidate = arg
                        break

            if candidate is not None:
                walk(candidate, f"{prefix}{name}.")
            else:
                keys.append(f"{prefix}{name}")

    walk(Config)
    return keys


def _complete_config_key(context: Any) -> list[str]:
    """Complete a dotted config key."""
    incomplete = getattr(context, "incomplete", "") or ""
    return [key for key in _all_config_keys() if key.startswith(incomplete)]


def _complete_config_value(context: Any) -> list[str]:
    """Complete the value for the config key already typed."""
    try:
        key_arg = context["key"]
    except KeyError:
        return []

    key = getattr(key_arg, "raw", None)
    if not key:
        key = getattr(key_arg, "value", None)
    if not isinstance(key, str) or not key:
        return []

    try:
        parts, annotation = _field_annotation(key)
    except CycloptsError:
        return []

    accepted = _accepted_values(tuple(parts))
    if accepted:
        return accepted

    nested = annotation
    while get_origin(nested) is Annotated:
        nested = get_args(nested)[0]

    if nested is bool:
        return ["true", "false"]

    if hasattr(nested, "__members__"):
        return [str(member.value) for member in nested]

    return []


@app.command(name="set", group=Panel.INTERACTIVE)
def set_value(
    key: Annotated[str, Parameter(completer=_complete_config_key)],
    value: Annotated[str, Parameter(completer=_complete_config_value)],
):
    """Set a configuration value.

    Use dotted keys like 'download.concurrency' or 'network.impersonate'.
    """
    parts, annotation = _field_annotation(key)
    parsed = _parse_value(annotation, value)

    config = Config.load()
    before = config.model_dump(mode="json", exclude_none=True)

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
        config = Config.model_validate(data)
    except ValidationError as exc:
        for error in exc.errors():
            loc = error["loc"]
            field = ".".join(str(part) for part in loc)
            msg = error["msg"]

            accepted = _accepted_values(loc)
            if accepted and not all(item in msg for item in accepted):
                msg = f"{msg}. Accepted values: [cyan]{', '.join(accepted)}[/]."

        raise CycloptsError(
            Text.from_markup(f'Invalid config value at "[red]{field}[/]": {msg}')
        ) from exc

    config.save()
    after = config.model_dump(mode="json", exclude_none=True)
    changed = _changed_data(before, after)

    if changed:
        return dict_to_table(changed)

    logger.info("'{key}' is already set to '{value}'.", key=key, value=value)


@app.command(name="get", group=Panel.INTERACTIVE)
def get_value(key: Annotated[str, Parameter(completer=_complete_config_key)]):
    """Get a configuration value."""
    _field_annotation(key)
    value = rgetattr(Config.load(), key)
    return dict_to_table(_nested_value(key, value))


@app.command(name="unset", group=Panel.INTERACTIVE)
def unset_value(key: Annotated[str, Parameter(completer=_complete_config_key)]):
    """Reset a configuration value to its default."""
    parts, _ = _field_annotation(key)
    config = Config.load()

    value = rgetattr(config, key)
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
    Config.model_validate(data).save()

    logger.success("'{key}' removed succesful.", key=key, value=value)
