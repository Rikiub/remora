from collections.abc import Iterable
from pathlib import Path
from typing import Annotated, Literal

from cyclopts import App, CycloptsError, CycloptsPanel, Parameter
from rich import traceback

from remora_cli.commands.config import app as config_app
from remora_cli.commands.download import download
from remora_cli.commands.extract import extract
from remora_cli.config import set_config_override
from remora_cli.parameters.display import DisplayParameters
from remora_cli.parameters.groups import Groups
from remora_cli.ui.rich import CONSOLE


def _parse_config(type_, value: str | Path | None) -> Path | Literal[False] | None:
    if value is None:
        return None
    if isinstance(value, Path):
        return value
    if isinstance(value, str):
        if value.lower() in ("false", "no", "off"):
            return False
        return Path(value)
    return value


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

    # Create commands
    @app.meta.default
    def main(
        *tokens: Annotated[
            str,
            Parameter(show=False, allow_leading_hyphen=True),
        ],
        config: Annotated[
            Path | bool,
            Parameter(
                help="Path to configuration file.",
                metavar="PATH",
                negative="--no-config",
                show_default=False,
                group=Groups.CONFIGURATION,
            ),
        ] = True,
    ):
        """Main CLI entrypoint callback."""
        set_config_override(config)
        return app(tokens)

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
