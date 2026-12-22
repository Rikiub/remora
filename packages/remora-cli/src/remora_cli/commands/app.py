from collections.abc import Iterable
from pathlib import Path
from typing import Annotated

import cyclopts
from cyclopts import App, CycloptsError, CycloptsPanel, Parameter
from rich import traceback

from remora.path import get_config_dir
from remora_cli.commands.config import app as config_app
from remora_cli.commands.download import download
from remora_cli.commands.extract import extract
from remora_cli.config import get_config_path
from remora_cli.parameters.display import DisplayParameters
from remora_cli.parameters.groups import Groups
from remora_cli.ui.rich import CONSOLE


def create() -> App:
    """Create root app."""
    app = App(
        help="Fishy data extractor/downloader ✨",
        help_format="rich",
        help_on_error=True,
        error_console=CONSOLE,
        default_parameter=Parameter(
            consume_multiple=True,  # Allow pass multiple arguments to a list parameter
        ),
    )

    # Setup Rich Traceback for better debugging experience
    app.register_install_completion_command()
    traceback.install(console=CONSOLE)

    # Init default display options
    DisplayParameters()

    # Config file
    config_path = get_config_path()

    @app.meta.default
    def main(
        *tokens: Annotated[str, Parameter(show=False, allow_leading_hyphen=True)],
        config: Annotated[
            Path | bool,
            Parameter(
                help="Path to configuration file.",
                metavar="",
                group=Groups.CONFIGURATION,
            ),
        ] = config_path,
    ):
        if config:
            app.config = cyclopts.config.Toml(
                config if isinstance(config, Path) else config_path,
                search_parents=True,
            )
        else:
            app.config = None

        return app(tokens)

    # Create commands
    app.command(download, group=Groups.SUBCOMMANDS)
    app.command(extract, group=Groups.SUBCOMMANDS)
    app.command(config_app)

    return app


def run(*tokens: None | str | Iterable[str]):
    """Run app and handle exceptions."""
    app = create()

    try:
        app.meta(*tokens)
    except CycloptsError as e:
        app.error_console.print(CycloptsPanel(e))
        raise SystemExit(1) from e
