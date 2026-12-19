from typing import Annotated
from urllib.parse import urlsplit

from pydantic import AfterValidator, AliasChoices, AnyUrl, Field, model_validator
from typing_extensions import TypeIs, override

from remora.models._base import EnsureNone, EnsureTuple, RemoraModel, YDLSerializable
from remora.models.metadata import (
    Channel,
    DateMetadata,
    Metrics,
    Thumbnails,
    Uploader,
)

# Types
URL_CHOICES = ("webpage_url", "original_url", "url")


def is_ydl_media(data) -> TypeIs[dict]:
    return isinstance(data, dict) and bool(
        data.get("extractor_key") or data.get("ie_key")
    )


def get_ydl_extractor_key(data: dict) -> str | None:
    return data.get("extractor_key") or data.get("ie_key")


def _is_music_host(host: str) -> bool:
    return host in (
        "music.youtube.com",
        "music.163.com",
        "soundcloud.com",
        "bandcamp.com",
    ) or host.endswith((".soundcloud.com", ".bandcamp.com"))


def _normalize_music_url(data: dict) -> None:
    """Preserve the original music-site URL when YDL canonicalizes it."""
    if not (original := data.get("original_url")):
        return

    original_host = urlsplit(str(original)).hostname
    if not original_host or not _is_music_host(original_host):
        return

    if webpage := data.get("webpage_url"):
        webpage_host = urlsplit(str(webpage)).hostname
        if webpage_host and _is_music_host(webpage_host):
            return

    data["webpage_url"] = original


# Base
class ExtractorInfo(RemoraModel):
    id: str
    name: str


class BaseExtract(YDLSerializable):
    extractor: ExtractorInfo

    @override
    def _to_ydl_dict(self) -> dict:
        info = super()._to_ydl_dict()
        info |= info["extractor"]
        return info

    @model_validator(mode="before")
    @classmethod
    def _validate_ydl_extractor(cls, data) -> dict:
        if is_ydl_media(data):
            extractor = data.get("extractor", None)
            if isinstance(extractor, dict):
                extractor = extractor.get("name")

            data["extractor"] = {
                "id": get_ydl_extractor_key(data),
                "name": extractor,
            }
        return data


class ExtractData(BaseExtract):
    """Base identifier for media objects."""

    # Identifier
    id: str
    url: Annotated[AnyUrl, Field(validation_alias=AliasChoices(*URL_CHOICES))]

    # Author
    uploader: Annotated[Uploader | None, EnsureNone] = None
    channel: Annotated[Channel | None, EnsureNone] = None

    # Contributors
    creators: Annotated[tuple[str, ...], EnsureTuple] = ()
    cast: Annotated[tuple[str, ...], EnsureTuple] = ()

    # Metadata
    date: DateMetadata = DateMetadata()
    metrics: Metrics = Metrics()
    thumbnails: Annotated[
        Thumbnails,
        AfterValidator(lambda c: c.sorted_by("best")),
    ] = Thumbnails()

    @property
    def _is_audio_only(self) -> bool:
        """Determine if the media only provides audio (like music or podcasts sites).

        This uses a very fixed list and shouldn't be used as source of truth for everything.
        """
        return bool(self.url.host and _is_music_host(self.url.host))

    @override
    def _to_ydl_dict(self):
        data = super()._to_ydl_dict()

        fields = [
            "date",
            "music",
            "metrics",
            "uploader",
            "channel",
        ]
        for f in fields:
            data |= data.get(f) or {}

        return data

    @model_validator(mode="before")
    @classmethod
    def _validate_ydl_base(cls, data) -> dict:
        if isinstance(data, dict):
            _normalize_music_url(data)

        if is_ydl_media(data):
            data["metrics"] = data
            data["date"] = data

            if (uploader := data.get("uploader", None)) and isinstance(uploader, str):
                data["uploader"] = {**data, "uploader": uploader}

            if (channel := data.get("channel", None)) and isinstance(channel, str):
                data["channel"] = {**data, "channel": channel}

            return data
        return data
