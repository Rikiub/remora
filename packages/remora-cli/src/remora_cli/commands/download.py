# ruff: noqa: B008

from __future__ import annotations

from enum import StrEnum

from cyclopts import App, CycloptsError, validators
from loguru import logger

from remora.exceptions import FFmpegNotFoundError
from remora.ffmpeg import get_ffmpeg_dir, validate_ffmpeg_dir
from remora.models import Playlist, Search
from remora_cli.parameters.display import DisplayParameters
from remora_cli.parameters.download import DownloadParameters
from remora_cli.parameters.network import NetworkParameters
from remora_cli.parameters.query import QueryParameter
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
    download: DownloadParameters = DownloadParameters(),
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
            get_ffmpeg_dir(download.ffmpeg_location)
        except FFmpegNotFoundError:
            logger.warning(
                "FFmpeg binaries not found. Download quality could be degraded and post-processing will be disabled."
            )
            download.ffmpeg_location = None

        config = load_config()
        client = remora.Client(
            download_options=await download.build_options(config.download),
            network_options=await network.build_options(config.network),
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
