"""Reusable option groups shared across commands."""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Annotated

from cyclopts import Parameter, validators

from remora.ffmpeg import validate_ffmpeg_dir
from remora.models import (
    AVContainerFormat,
    DownloadOptions,
    EmbedKind,
    RichAVContainer,
    SidecarKind,
    StreamQuality,
)
from remora.template import validate_template
from remora_cli.parameters.helpers import apply_overrides


def _validate_ffmpeg(type_, value):
    if value:
        validators.Path(
            exists=True,
            file_okay=False,
            dir_okay=True,
        )(type_, value)
        validate_ffmpeg_dir(value)


class Panel(StrEnum):
    FILTERS = "Filter"
    DOWNLOADER = "Download"
    POST_PROCESS = "Post-process"


@Parameter(name="*")
@dataclass(slots=True)
class DownloadParameters:
    # FILTER
    format_type: Annotated[
        AVContainerFormat | None,
        Parameter(
            name="format",
            help="Stream type to prioritize. Defaults to best available.",
            short_alias=True,
            show_default=False,
            group=Panel.FILTERS,
        ),
    ] = None
    quality: Annotated[
        int | StreamQuality | None,
        Parameter(
            help="Prefered target quality. Applies to video by default, but respects --type if provided.",
            metavar="INT",
            short_alias=True,
            group=Panel.FILTERS,
        ),
    ] = None
    languages: Annotated[
        tuple[str, ...] | None,
        Parameter(
            help="Prefered audio and subtitle languages (e.g. [green]en[/] and [green]es[/]).",
            negative=False,
            group=Panel.FILTERS,
        ),
    ] = None
    streams: Annotated[
        bool | None,
        Parameter(
            help="Include or skip streams download; fetch metadata only.",
            group=Panel.FILTERS,
        ),
    ] = None
    # DOWNLOADER
    output_template: Annotated[
        str | None,
        Parameter(
            name="output",
            help="Path template for the saved file.",
            short_alias=True,
            metavar="TEMPLATE",
            group=Panel.DOWNLOADER,
            validator=lambda type, v: validate_template(v) if v else None,
        ),
    ] = None
    sidecars: Annotated[
        bool | tuple[SidecarKind, ...] | None,
        Parameter(
            help="Which artifacts to write as separate files beside the media.",
            negative=False,
            group=Panel.DOWNLOADER,
        ),
    ] = None
    skip_existing: Annotated[
        bool | None,
        Parameter(
            help="Skip downloading if a file with the same name already exists, regardless of extension.",
            group=Panel.DOWNLOADER,
            negative=False,
            negative_alias="--overwrite",
        ),
    ] = None
    concurrency: Annotated[
        int | None,
        Parameter(
            help="Limit of simultaneous downloads.",
            group=Panel.DOWNLOADER,
        ),
    ] = None
    # POST-PROCESS
    convert_to: Annotated[
        RichAVContainer | None,
        Parameter(
            name="convert",
            help="Remux or recode the downloaded file into a specific container.",
            metavar="CONTAINER",
            short_alias=True,
            show_default=False,
            group=Panel.POST_PROCESS,
        ),
    ] = None
    embeds: Annotated[
        bool | tuple[EmbedKind, ...] | None,
        Parameter(
            help="Which artifacts to embed into the media file.",
            negative=False,
            group=Panel.POST_PROCESS,
        ),
    ] = None
    ffmpeg_location: Annotated[
        Path | None,
        Parameter(
            help="FFmpeg and FFprobe executable directory to use.",
            metavar="DIRECTORY",
            show_default=False,
            group=Panel.POST_PROCESS,
            validator=_validate_ffmpeg,
        ),
    ] = None

    async def build_options(
        self, download_config: DownloadOptions | None = None
    ) -> DownloadOptions:
        from remora_cli.config import load_config

        if not download_config:
            download_config = load_config().download

        return apply_overrides(download_config, self)
