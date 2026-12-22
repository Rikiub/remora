"""Reusable option groups shared across commands."""

from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Annotated

from cyclopts import Parameter, validators

from remora.constants import (
    DEFAULT_LANGUAGE,
    DEFAULT_MEDIA_CONCURRENCY,
    DEFAULT_TEMPLATE,
)
from remora.ffmpeg import validate_ffmpeg_dir
from remora.models import (
    AVContainer,
    AVContainerFormat,
    DownloadOptions,
    EmbedKind,
    RichAVContainer,
    SidecarKind,
    StreamQuality,
)
from remora.models.types import StrPath
from remora.template import validate_template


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
    type: Annotated[
        AVContainerFormat | None,
        Parameter(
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
    ] = (DEFAULT_LANGUAGE,)
    streams: Annotated[
        bool,
        Parameter(
            help="Include or skip streams download; fetch metadata only.",
            group=Panel.FILTERS,
        ),
    ] = True
    # DOWNLOADER
    output: Annotated[
        StrPath,
        Parameter(
            help="Path template for the saved file.",
            short_alias=True,
            metavar="TEMPLATE",
            group=Panel.DOWNLOADER,
            validator=lambda type, v: validate_template(v) if v else None,
        ),
    ] = DEFAULT_TEMPLATE
    sidecars: Annotated[
        bool | tuple[SidecarKind, ...],
        Parameter(
            help="Which artifacts to write as separate files beside the media.",
            negative=False,
            group=Panel.DOWNLOADER,
        ),
    ] = False
    skip_existing: Annotated[
        bool,
        Parameter(
            help="Skip downloading if a file with the same name already exists, regardless of extension.",
            group=Panel.DOWNLOADER,
            negative=False,
            negative_alias="--overwrite",
        ),
    ] = True
    concurrency: Annotated[
        int | None,
        Parameter(
            help="Limit of simultaneous downloads.",
            group=Panel.DOWNLOADER,
        ),
    ] = DEFAULT_MEDIA_CONCURRENCY
    # POST-PROCESS
    convert: Annotated[
        RichAVContainer | AVContainer | None,
        Parameter(
            help="Remux or recode the downloaded file into a specific container.",
            metavar="CONTAINER",
            short_alias=True,
            show_default=False,
            group=Panel.POST_PROCESS,
        ),
    ] = None
    embeds: Annotated[
        bool | tuple[EmbedKind, ...],
        Parameter(
            help="Which artifacts to embed into the media file.",
            negative=False,
            group=Panel.POST_PROCESS,
        ),
    ] = True
    ffmpeg_location: Annotated[
        StrPath | None,
        Parameter(
            help="FFmpeg and FFprobe executable directory to use.",
            metavar="DIRECTORY",
            show_default=False,
            group=Panel.POST_PROCESS,
            validator=_validate_ffmpeg,
        ),
    ] = None

    async def build_options(self) -> DownloadOptions:
        data = asdict(self)
        data |= {
            "format_type": self.type,
            "convert_to": self.convert,
            "output_template": self.output,
        }
        return DownloadOptions(**data)
