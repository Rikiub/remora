"""Reusable option groups shared across commands."""

from collections.abc import Generator
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, get_args

from cyclopts import Parameter, validators

from remora.cookies import BrowserName
from remora.logs import LoggingLevels
from remora.models import (
    Cookies,
    ImpersonateClient,
    NetworkOptions,
    validate_impersonate_target,
)
from remora_cli.parsers import Query

_BROWSER_NAMES = get_args(BrowserName)

QueryParameter = Annotated[
    Generator[Query],
    Parameter(
        help="""[green]URLs[/] and [green]queries[/] to process.
- Insert a [green]URL[/] to process.
- Insert a [green]service[/]:[green]query[/] to search and process.
""",
        negative=False,
        allow_leading_hyphen=True,
        converter=lambda type_, tokens: Query.parse(type_, tokens),
    ),
]


@Parameter(name="*", group="Display")
@dataclass(slots=True)
class DisplayParameters:
    """Commons options for the display of logs and visuals."""

    quiet: Annotated[
        bool,
        Parameter(
            help="Supress screen information.",
            negative=False,
        ),
    ] = False
    verbose: Annotated[
        bool,
        Parameter(
            help="Display more information on screen.",
            negative=False,
        ),
    ] = False

    @property
    def log_level(self) -> LoggingLevels:
        if self.quiet:
            return "CRITICAL"
        elif self.verbose:
            return "DEBUG"
        else:
            return "INFO"

    def __post_init__(self):
        from remora_cli.logs import setup_logging

        setup_logging(self.log_level)


def _validate_cookies(type_, value):
    if not isinstance(value, Path):
        return

    try:
        validators.Path(
            exists=True,
            file_okay=True,
            dir_okay=False,
            ext=["txt", "json"],
        )(type_, value)
    except ValueError:
        browsers = ", ".join(_BROWSER_NAMES)
        raise ValueError(
            f'"{value}" must be an existing cookies file (.txt or .json) '
            f"or a supported browser: {browsers}"
        ) from None


@Parameter(name="*", group="Network")
@dataclass(slots=True)
class NetworkParameters:
    """Commons network options."""

    cookies: Annotated[
        BrowserName | Path | None,
        Parameter(
            help="Path to a cookies file or browser name to extract cookies from.",
            metavar="FILE|BROWSER",
            validator=_validate_cookies,
        ),
    ] = None
    proxy: Annotated[
        str | None,
        Parameter(
            help="HTTP/HTTPS/SOCKS5 proxy URL.",
            metavar="URL",
        ),
    ] = None
    impersonate: Annotated[
        ImpersonateClient | str | None,
        Parameter(
            help="Target browser to impersonate.",
            metavar="BROWSER",
            validator=lambda type, v: validate_impersonate_target(v) if v else None,
        ),
    ] = None

    async def build_options(self) -> NetworkOptions:
        from remora_cli.config import load_config

        config = load_config().network

        sel_cookies = self.cookies if self.cookies is not None else config.cookies
        sel_proxy = self.proxy if self.proxy is not None else config.proxy
        sel_impersonate = (
            self.impersonate if self.impersonate is not None else config.impersonate
        )

        if not sel_cookies:
            cookies = None
        elif isinstance(sel_cookies, Path):
            cookies = Cookies.from_file(sel_cookies)
        elif isinstance(sel_cookies, str) and Path(sel_cookies).is_file():
            cookies = Cookies.from_file(Path(sel_cookies))
        else:
            from typing import cast

            from remora.cookies import BrowserName, extract_cookies_from_browser

            cookies = await extract_cookies_from_browser(cast(BrowserName, sel_cookies))

        # Init options
        network = NetworkOptions(
            cookies=cookies,
            proxy=sel_proxy,  # type: ignore[arg-type]
        )

        # Set as copy to avoid trigger validation again
        network = network.model_copy(
            update={
                "impersonate": sel_impersonate,
            }
        )

        # Return validated options
        return network
