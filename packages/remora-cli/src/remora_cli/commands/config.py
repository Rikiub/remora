from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from cyclopts import App, Parameter
from rich.json import JSON
from rich.syntax import Syntax

from remora_cli.config import get_config_path, load_config, save_config
from remora_cli.pipeline.extractor import dict_to_table
from remora_cli.ui.rich import CONSOLE, Console, smart_print


class Panel(StrEnum):
    CONFIG = "Configuration"


app = App(
    name="config",
    group="Subcommands",
    help="Manage configuration options.",
)


@app.command
def path():
    """Show configuration file path."""
    config_path = get_config_path()
    smart_print(str(config_path))


@app.command
def show(
    *,
    format: Annotated[
        Literal["table", "json", "toml"] | None,
        Parameter(
            help="Output format of configuration.",
            short_alias=True,
            group=Panel.CONFIG,
        ),
    ] = None,
):
    """Show current configuration."""
    import json

    import tomli_w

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
        CONSOLE.print(
            f"[yellow]Configuration file already exists at {config_path}. Use --force to overwrite.[/]"
        )
        return

    from remora_cli.config import Config

    config = Config()
    save_config(config)
    CONSOLE.print(f"[green]Successfully initialized configuration at {config_path}[/]")
