from collections.abc import Callable
from pathlib import Path
from typing import Literal

import anyio
import httpx
import pytest
from pytest_mock import MockerFixture

import remora.downloader.stream._core.httpx as httpx_module
from remora.downloader.stream._core.httpx import HttpxStreamDownloader
from remora.exceptions import DownloaderError
from remora.models.container import CodecInfo
from remora.models.progress.stream import (
    StreamCompleted,
    StreamContinuous,
    StreamSegmented,
)
from remora.models.stream import StreamFragment, VideoInfo, VideoStream

URL = "https://example.com/media"
PAYLOAD = bytes(range(64))

Handler = Callable[[httpx.Request], httpx.Response]


# Helpers
def make_stream(
    url: str = URL,
    protocol: str = "https",
    fragments: tuple[StreamFragment, ...] | None = None,
    size_bytes: int | None = None,
    size_type: Literal["exact", "estimated", "unknown"] = "unknown",
) -> VideoStream:
    return VideoStream(
        id="video",
        url=url,
        protocol=protocol,
        container="mp4",
        size_type=size_type,
        size_bytes=size_bytes,
        fragments=fragments,
        video=VideoInfo(codec=CodecInfo(original="h264")),
    )


def make_downloader(
    handler: Handler,
    output_path: Path,
    stream: VideoStream | None = None,
    retries: int = 3,
    concurrency: int = 4,
) -> HttpxStreamDownloader:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return HttpxStreamDownloader(
        stream=stream or make_stream(),
        output_path=output_path,
        client=client,
        retries=retries,
        concurrency=concurrency,
    )


def parse_range(value: str) -> tuple[int, int | None]:
    start, end = value.removeprefix("bytes=").split("-")
    return int(start), int(end) if end else None


async def run(downloader: HttpxStreamDownloader):
    states = []

    async with downloader as progress:
        async for state in progress:
            states.append(state)

    return states


# Range requests
async def test_downloads_in_parallel_when_range_is_supported(tmp_path: Path):
    """A 206 response to the probe splits the payload across workers."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Range"]
        start, end = parse_range(request.headers["Range"])
        end = len(PAYLOAD) - 1 if end is None else end
        return httpx.Response(
            206,
            content=PAYLOAD[start : end + 1],
            headers={"Content-Range": f"bytes {start}-{end}/{len(PAYLOAD)}"},
        )

    downloader = make_downloader(handler, tmp_path / "video.download")
    states = await run(downloader)

    assert (tmp_path / "video.mp4").read_bytes() == PAYLOAD
    assert isinstance(states[-1], StreamCompleted)
    assert any(isinstance(state, StreamContinuous) for state in states)


async def test_downloads_single_stream_when_range_is_ignored(tmp_path: Path):
    """A 200 response to the probe downloads the whole body in one request."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=PAYLOAD,
            headers={"Content-Length": str(len(PAYLOAD))},
        )

    output = tmp_path / "video.download"
    output.touch()  # Simulates a pre-created temp file

    downloader = make_downloader(handler, output)
    states = await run(downloader)

    assert (tmp_path / "video.mp4").read_bytes() == PAYLOAD
    assert isinstance(states[-1], StreamCompleted)
    assert any(isinstance(state, StreamContinuous) for state in states)


async def test_save_range_resumes_from_existing_bytes(tmp_path: Path):
    """An existing part file is resumed from its current size."""
    seen_ranges: list[str] = []
    part = anyio.Path(tmp_path / "video.part0")
    await part.write_bytes(PAYLOAD[:20])

    def handler(request: httpx.Request) -> httpx.Response:
        seen_ranges.append(request.headers["Range"])
        start, _ = parse_range(request.headers["Range"])
        return httpx.Response(
            206,
            content=PAYLOAD[start:],
            headers={
                "Content-Range": f"bytes {start}-{len(PAYLOAD) - 1}/{len(PAYLOAD)}"
            },
        )

    downloader = make_downloader(handler, tmp_path / "video.download")
    await downloader._save_range(part, URL)

    assert seen_ranges == ["bytes=20-"]
    assert await part.read_bytes() == PAYLOAD
    assert downloader.downloaded_bytes == len(PAYLOAD)


# Retries
async def test_retries_transient_failures(tmp_path: Path, mocker: MockerFixture):
    """A failing range request is retried until it succeeds."""
    mocker.patch.object(httpx_module.anyio, "sleep", new=mocker.AsyncMock())
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return httpx.Response(500)
        return httpx.Response(200, content=PAYLOAD)

    part = anyio.Path(tmp_path / "video.part0")
    await part.touch()

    downloader = make_downloader(handler, tmp_path / "video.download", retries=3)
    await downloader._save_range(part, URL)

    assert attempts == 3
    assert await part.read_bytes() == PAYLOAD


async def test_raises_after_retries_are_exhausted(
    tmp_path: Path, mocker: MockerFixture
):
    """The last failed attempt propagates the HTTP error."""
    mocker.patch.object(httpx_module.anyio, "sleep", new=mocker.AsyncMock())
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(500)

    part = anyio.Path(tmp_path / "video.part0")
    await part.touch()

    downloader = make_downloader(handler, tmp_path / "video.download", retries=2)

    with pytest.raises(httpx.HTTPStatusError):
        await downloader._save_range(part, URL)

    assert attempts == 2


# Segments
async def test_downloads_pre_parsed_fragments_in_order(tmp_path: Path):
    """Pre-parsed fragments are fetched and concatenated by index."""
    chunks = {
        "https://example.com/a": b"AAA",
        "https://example.com/b": b"BBB",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=chunks[str(request.url)])

    stream = make_stream(
        protocol="m3u8",
        fragments=(
            StreamFragment(url="https://example.com/a"),
            StreamFragment(url="https://example.com/b"),
        ),
    )
    downloader = make_downloader(handler, tmp_path / "video.download", stream=stream)
    states = await run(downloader)

    assert (tmp_path / "video.mp4").read_bytes() == b"AAABBB"
    assert isinstance(states[-1], StreamCompleted)
    assert any(isinstance(state, StreamSegmented) for state in states)
    assert not list(tmp_path.glob("*.part*"))


async def test_parses_m3u8_manifest_and_joins_relative_urls(tmp_path: Path):
    """M3U8 manifests yield init maps and segments as absolute URLs."""
    manifest = (
        '#EXTM3U\n#EXT-X-MAP:URI="init.mp4"\n#EXTINF:1,\n'
        "segment0.ts\nhttps://cdn.example.com/segment1.ts"
    )
    chunks = {
        "https://example.com/stream.m3u8": manifest.encode(),
        "https://example.com/init.mp4": b"INIT",
        "https://example.com/segment0.ts": b"S0",
        "https://cdn.example.com/segment1.ts": b"S1",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=chunks[str(request.url)])

    stream = make_stream(url="https://example.com/stream.m3u8", protocol="m3u8")
    downloader = make_downloader(handler, tmp_path / "video.download", stream=stream)

    await run(downloader)

    assert (tmp_path / "video.mp4").read_bytes() == b"INITS0S1"


async def test_dash_without_fragments_raises(tmp_path: Path):
    """DASH manifests cannot be parsed manually without fragments."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("No request expected")

    stream = make_stream(protocol="http_dash_segments")
    downloader = make_downloader(handler, tmp_path / "video.download", stream=stream)

    with pytest.raises(DownloaderError, match="Cannot manually parse"):
        await run(downloader)


async def test_empty_manifest_raises(tmp_path: Path):
    """A manifest with no segments raises a downloader error."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"#EXTM3U\n")

    stream = make_stream(url="https://example.com/stream.m3u8", protocol="m3u8")
    downloader = make_downloader(handler, tmp_path / "video.download", stream=stream)

    with pytest.raises(DownloaderError, match="No segments found"):
        await run(downloader)


async def test_unsupported_protocol_raises_downloader_error(tmp_path: Path):
    """Protocols outside the supported set are rejected."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("No request expected")

    stream = make_stream(protocol="rtmp")
    downloader = make_downloader(handler, tmp_path / "video.download", stream=stream)

    with pytest.raises(DownloaderError, match="Unable to handle protocol"):
        await run(downloader)
