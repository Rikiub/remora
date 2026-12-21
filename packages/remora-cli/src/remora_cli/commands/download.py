# ruff: noqa: B008

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Annotated

from cyclopts import App, CycloptsError, Parameter, validators
from loguru import logger

from remora.exceptions import FFmpegNotFoundError
from remora.ffmpeg import get_ffmpeg_dir, validate_ffmpeg_dir
from remora.models import (
    AVContainerFormat,
    EmbedKind,
    Playlist,
    RichAVContainer,
    Search,
    SidecarKind,
    StreamQuality,
)
from remora.template import validate_template
from remora_cli.parameters import (
    DisplayParameters,
    NetworkParameters,
    QueryParameter,
)
from remora_cli.ui.progress_display import ProgressDisplay
from remora_cli.ui.rich import CONSOLE


class Panel(StrEnum):
    FILTERS = "Filter"
    DOWNLOADER = "Download"
    POST_PROCESS = "Post-process"


app = App()


def _validate_ffmpeg(type_, value):
    if value:
        validators.Path(
            exists=True,
            file_okay=False,
            dir_okay=True,
        )(type_, value)
        validate_ffmpeg_dir(value)


@app.command
async def download(
    query: QueryParameter,
    *,
    # FILTER
    type: Annotated[
        AVContainerFormat | None,
        Parameter(
            help="Stream type to prioritize. Defaults to best available.",
            short_alias=True,
            show_default=False,
            group=Panel.FILTERS,
        ),
    ] = None,
    quality: Annotated[
        int | StreamQuality | None,
        Parameter(
            help="Prefered target quality. Applies to video by default, but respects --type if provided.",
            metavar="INT",
            short_alias=True,
            group=Panel.FILTERS,
        ),
    ] = None,
    languages: Annotated[
        tuple[str, ...] | None,
        Parameter(
            help="Prefered audio and subtitle languages (e.g. [green]en[/] and [green]es[/]).",
            negative=False,
            group=Panel.FILTERS,
        ),
    ] = None,
    streams: Annotated[
        bool | None,
        Parameter(
            help="Include or skip streams download; fetch metadata only.",
            group=Panel.FILTERS,
        ),
    ] = None,
    # DOWNLOADER
    output: Annotated[
        str | None,
        Parameter(
            help="Path template for the saved file.",
            short_alias=True,
            metavar="TEMPLATE",
            group=Panel.DOWNLOADER,
            validator=lambda type, v: validate_template(v) if v else None,
        ),
    ] = None,
    sidecars: Annotated[
        bool | tuple[SidecarKind, ...] | None,
        Parameter(
            help="Which artifacts to write as separate files beside the media.",
            negative=False,
            group=Panel.DOWNLOADER,
        ),
    ] = None,
    skip_existing: Annotated[
        bool | None,
        Parameter(
            help="Skip downloading if a file with the same name already exists, regardless of extension.",
            group=Panel.DOWNLOADER,
            negative=False,
            negative_alias="--overwrite",
        ),
    ] = None,
    concurrency: Annotated[
        int | None,
        Parameter(
            help="Limit of simultaneous downloads.",
            group=Panel.DOWNLOADER,
        ),
    ] = None,
    # POST-PROCESS
    convert: Annotated[
        RichAVContainer | None,
        Parameter(
            help="Remux or recode the downloaded file into a specific container.",
            metavar="CONTAINER",
            short_alias=True,
            show_default=False,
            group=Panel.POST_PROCESS,
        ),
    ] = None,
    embeds: Annotated[
        bool | tuple[EmbedKind, ...] | None,
        Parameter(
            help="Which artifacts to embed into the media file.",
            negative=False,
            group=Panel.POST_PROCESS,
        ),
    ] = None,
    ffmpeg_location: Annotated[
        Path | None,
        Parameter(
            help="FFmpeg and FFprobe executable directory to use.",
            metavar="DIRECTORY",
            show_default=False,
            group=Panel.POST_PROCESS,
            validator=_validate_ffmpeg,
        ),
    ] = None,
    # SHARED
    network: NetworkParameters = NetworkParameters(),
    display: DisplayParameters = DisplayParameters(),
):
    """Download video/audio from [green]URL[/] or search [green]service[/]."""

    # Lazy startup
    with CONSOLE.status("Starting[blink]...[/]"):
        import remora
        from remora_cli.config import load_config
        from remora_cli.pipeline.extractor import extract_queries

        try:
            get_ffmpeg_dir(ffmpeg_location)
        except FFmpegNotFoundError:
            logger.warning(
                "FFmpeg binaries not found. Download quality could be degraded and post-processing will be disabled."
            )
            ffmpeg_location = None

        config = load_config()
        download_options = config.download.model_copy(
            update={
                k: v
                for k, v in {
                    "output_template": output,
                    "skip_existing": skip_existing,
                    "concurrency": concurrency,
                    "format_type": type,
                    "quality": quality,
                    "languages": languages,
                    "streams": streams,
                    "embeds": embeds,
                    "sidecars": sidecars,
                    "convert_to": convert,
                    "ffmpeg_location": ffmpeg_location,
                }.items()
                if v is not None
            }
        )

        client = remora.Client(
            download_options=download_options,
            network_options=await network.build_options(),
        )

    async with client:
        async for target, result in extract_queries(query, client):
            if isinstance(result, (Playlist, Search)) and not result.entries.medias():
                url = (
                    result.url
                    if isinstance(result, Playlist)
                    else f"{result.service}:{result.query}"
                )
                raise CycloptsError(f"{url} don't have medias to download")

            if isinstance(result, Search):
                result = result.entries.medias()[0]

            async with (
                ProgressDisplay(display.quiet) as bar,
                client.download_playlist(result) as progress,
            ):
                async for state in progress:
                    await bar.playlist_callback(state)
