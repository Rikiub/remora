from remora.downloader.selector import StreamSelector
from remora.models.container import CodecInfo
from remora.models.media import ExtractorInfo
from remora.models.media.item import Media
from remora.models.metadata.size import Resolution
from remora.models.options.download import DownloadOptions
from remora.models.stream import Stream
from remora.models.stream.item import (
    AudioInfo,
    AudioStream,
    MuxedStream,
    VideoInfo,
    VideoStream,
)


# Tests
def test_prefers_pair_when_both_better_than_muxed():
    """Prefer merging separate streams when both beat the muxed one."""
    media = make_media(
        muxed_stream(height=720, audio_bitrate=128),
        video_stream(height=1080),
        audio_stream(bitrate=128, codec="opus"),
    )
    results = resolve(media)

    assert not check_type(results, MuxedStream)
    assert check_type(results, VideoStream)
    assert check_type(results, AudioStream)


def test_prefers_muxed_when_better_than_pair():
    """Prefer the complete muxed stream when it is better than the pair."""
    media = make_media(
        muxed_stream(height=1080, audio_bitrate=128),
        video_stream(height=720),
        audio_stream(bitrate=48),
    )
    results = resolve(media)

    assert check_type(results, MuxedStream)
    assert not check_type(results, VideoStream)
    assert not check_type(results, AudioStream)


def test_prefers_pair_when_muxed_not_strictly_better():
    """The muxed stream must be strictly better on both parts to win."""
    media = make_media(
        muxed_stream(height=1080, audio_bitrate=128),
        video_stream(height=1080),
        audio_stream(bitrate=128),
    )
    results = resolve(media)

    assert not check_type(results, MuxedStream)
    assert check_type(results, VideoStream)
    assert check_type(results, AudioStream)


def test_prefers_muxed_when_merge_not_available():
    """Without merging, the complete muxed stream is always preferred."""
    media = make_media(
        muxed_stream(height=720, audio_bitrate=128),
        video_stream(height=1080),
        audio_stream(bitrate=128, codec="opus"),
    )
    results = StreamSelector(
        download_options=DownloadOptions(),
        merge_available=False,
    ).resolve(media)

    assert check_type(results, MuxedStream)
    assert not check_type(results, VideoStream)
    assert not check_type(results, AudioStream)


def test_audio_only_format():
    """Audio format selection still returns only the audio stream."""
    media = make_media(
        muxed_stream(height=1080),
        audio_stream(bitrate=128),
    )
    selector = StreamSelector(DownloadOptions(format_type="audio"))
    results = selector.resolve(media)

    assert not check_type(results, MuxedStream)
    assert not check_type(results, VideoStream)
    assert check_type(results, AudioStream)


def test_music_site_returns_only_audio():
    """Music site URLs should select only the audio stream."""
    media = make_media(
        muxed_stream(height=1080),
        video_stream(height=1080),
        audio_stream(bitrate=128),
        webpage_url="https://www.youtube.com/watch?v=test",
        original_url="https://music.youtube.com/watch?v=test",
    )
    results = resolve(media)

    assert str(media.url) == "https://music.youtube.com/watch?v=test"
    assert media._is_audio_only
    assert not check_type(results, MuxedStream)
    assert not check_type(results, VideoStream)
    assert check_type(results, AudioStream)


def test_regular_youtube_returns_video():
    """Regular YouTube URLs should not be treated as audio-only."""
    media = make_media(
        muxed_stream(height=1080),
        video_stream(height=1080),
        audio_stream(bitrate=128),
        webpage_url="https://www.youtube.com/watch?v=test",
        original_url="https://www.youtube.com/watch?v=test",
    )
    results = resolve(media)

    assert not media._is_audio_only
    assert check_type(results, VideoStream)
    assert check_type(results, AudioStream)


def test_falls_back_to_pair_without_muxed():
    """Without any muxed stream, the pair is always selected."""
    media = make_media(
        video_stream(height=1080),
        audio_stream(bitrate=128),
    )
    results = resolve(media)

    assert not check_type(results, MuxedStream)
    assert check_type(results, VideoStream)
    assert check_type(results, AudioStream)


def test_falls_back_to_muxed_without_separates():
    """A muxed stream is used when no separate video and audio exist."""
    media = make_media(muxed_stream(height=1080))
    results = resolve(media)
    assert check_type(results, MuxedStream)


def test_extract_best_does_not_mix_stream_types():
    """Each stream type must select from its own candidate list."""
    selector = StreamSelector(DownloadOptions())
    media = make_media(
        muxed_stream(height=1080),
        video_stream(height=720),
        audio_stream(bitrate=128),
    )

    muxed = selector._extract_best(media.streams, MuxedStream)
    video = selector._extract_best(media.streams, VideoStream)
    audio = selector._extract_best(media.streams, AudioStream)

    assert muxed
    assert video
    assert audio


# Helpers
URL = "https://example.com/video"


def check_type(lst: list[Stream], type_: type[Stream]) -> bool:
    return any(type(s) is type_ for s in lst)


def resolve(media: Media, **kwargs) -> list[Stream]:
    return StreamSelector().resolve(media, **kwargs)


def make_media(*streams, **kwargs) -> Media:
    kwargs.setdefault("url", URL)
    return Media(
        extractor=ExtractorInfo(id="Youtube", name="youtube"),
        id="test",
        title="Test",
        streams=list(streams),
        **kwargs,
    )


def video_stream(
    height: int,
    id: str = "video",
    codec: str = "h264",
    fps: float | None = None,
) -> VideoStream:
    return VideoStream(
        id=id,
        url=URL,
        protocol="https",
        container="mp4",
        size_type="unknown",
        video=VideoInfo(
            codec=CodecInfo(original=codec),
            resolution=Resolution(
                width=int(height * 16 / 9),
                height=height,
            ),
            fps=fps,
        ),
    )


def audio_stream(
    bitrate: float | None,
    id: str = "audio",
    codec: str = "aac",
    channels: int = 2,
    sample_rate: float = 44100,
) -> AudioStream:
    return AudioStream(
        id=id,
        url=URL,
        protocol="https",
        container="m4a",
        size_type="unknown",
        audio=AudioInfo(
            codec=CodecInfo(original=codec),
            bitrate=bitrate,
            channels=channels,
            sample_rate=sample_rate,
        ),
    )


def muxed_stream(
    height: int,
    id: str = "muxed",
    audio_bitrate: float | None = None,
    video_codec: str = "h264",
    audio_codec: str = "aac",
) -> MuxedStream:
    return MuxedStream(
        id=id,
        url=URL,
        protocol="https",
        container="mp4",
        size_type="unknown",
        video=VideoInfo(
            codec=CodecInfo(original=video_codec),
            resolution=Resolution(
                width=int(height * 16 / 9),
                height=height,
            ),
        ),
        audio=AudioInfo(
            codec=CodecInfo(original=audio_codec),
            bitrate=audio_bitrate,
            channels=2,
            sample_rate=44100,
        ),
    )
