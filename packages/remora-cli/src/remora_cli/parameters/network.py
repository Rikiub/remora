"""Reusable option groups shared across commands."""

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Annotated, get_args

from cyclopts import CycloptsError, Parameter, validators
from pydantic import AnyUrl

from remora.constants import DEFAULT_IMPERSONATE_TARGET
from remora.cookies import BrowserName
from remora.models import (
    Cookies,
    ImpersonateClient,
    NetworkOptions,
    validate_impersonate_target,
)

_BROWSER_NAMES = get_args(BrowserName)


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
        AnyUrl | None,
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
    ] = DEFAULT_IMPERSONATE_TARGET

    async def build_options(self) -> NetworkOptions:
        cookies = self.cookies

        if cookies is not None and not isinstance(cookies, Cookies):
            if isinstance(cookies, Path):
                cookies = Cookies.from_file(cookies)
            elif isinstance(cookies, str) and Path(cookies).is_file():
                cookies = Cookies.from_file(Path(cookies))
            else:
                from remora.cookies import extract_cookies_from_browser

                try:
                    cookies = await extract_cookies_from_browser(cookies)
                except (FileNotFoundError, AttributeError) as error:
                    raise CycloptsError(str(error))

        data = asdict(self)
        data["cookies"] = cookies

        return NetworkOptions(**data)
