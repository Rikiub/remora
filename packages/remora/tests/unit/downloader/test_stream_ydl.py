from pathlib import Path

import anyio
import pytest
from pytest_mock import MockerFixture

import remora.downloader.stream._core.httpx as httpx_module
import remora.downloader.stream._core.ydl as ydl_module
from remora import _ydl
from remora.downloader.stream._core.ydl import YDLStreamDownloader
from remora.downloader.stream.main import StreamDownloader
from remora.exceptions import DownloaderError
from remora.models.container import CodecInfo
from remora.models.options import DownloadOptions
from remora.models.progress.stream import (
    StreamCompleted,
    StreamContinuous,
    StreamSegmented,
    StreamState,
)
from remora.models.stream import VideoInfo, VideoStream
from remora.session import Session

URL = "https://example.com/media"


# Helpers
def make_stream(protocol: str = "https") -> VideoStream:
    return VideoStream(
        id="video",
        url=URL,
        protocol=protocol,
        container="mp4",
        video=VideoInfo(codec=CodecInfo(original="h264")),
    )


def make_session() -> Session:
    """Session with retry/concurrency options; no request is ever made."""
    return Session.create(
        download_options=DownloadOptions(concurrency=2, retries=2),
    )


def make_downloader(
    tmp_path: Path, stream: VideoStream | None = None
) -> YDLStreamDownloader:
    return YDLStreamDownloader(
        stream=stream or make_stream(),
        output_path=tmp_path / "video.download",
        ydl_session=_ydl.Session.create(),
    )


def patch_httpx_failure(mocker: MockerFixture, error: Exception):
    """Make the primary httpx downloader fail on entry."""

    class StubHttpxDownloader:
        def __init__(self, **_kwargs) -> None:
            pass

        async def __aenter__(self):
            raise error

        async def __aexit__(self, *_exc_info) -> bool:
            return False

    return mocker.patch.object(
        httpx_module, "HttpxStreamDownloader", StubHttpxDownloader
    )


async def run(downloader):
    states = []

    async with downloader as progress:
        async for state in progress:
            states.append(state)

    return states


async def capture(downloader: YDLStreamDownloader, *events: dict) -> list[StreamState]:
    send, receive = anyio.create_memory_object_stream[StreamState](100)
    downloader._send_stream = send

    for event in events:
        downloader._ydl_progress(event)

    await send.aclose()
    return [state async for state in receive]


# Fallback from the httpx downloader
async def test_falls_back_to_ydl_when_protocol_is_incompatible(
    tmp_path: Path, mocker: MockerFixture
):
    """A TypeError from the httpx downloader hands over to YDL."""
    patch_httpx_failure(mocker, TypeError("incompatible protocol"))

    file_path = tmp_path / "video.mp4"
    download_format = mocker.patch.object(
        ydl_module._ydl.Downloader,
        "download_format",
        return_value=file_path,
    )

    downloader = StreamDownloader(
        make_stream(protocol="rtmp"),
        tmp_path / "video.download",
        session=make_session(),
    )
    states = await run(downloader)

    download_format.assert_called_once()
    assert isinstance(states[-1], StreamCompleted)
    assert states[-1].file_path == file_path


async def test_falls_back_to_ydl_after_httpx_403(tmp_path: Path, mocker: MockerFixture):
    """A 403 from the httpx downloader is retried through YDL."""
    patch_httpx_failure(mocker, DownloaderError("Forbidden", status_code=403))

    file_path = tmp_path / "video.mp4"
    download_format = mocker.patch.object(
        ydl_module._ydl.Downloader,
        "download_format",
        return_value=file_path,
    )

    downloader = StreamDownloader(
        make_stream(),
        tmp_path / "video.download",
        session=make_session(),
    )
    states = await run(downloader)

    download_format.assert_called_once()
    assert download_format.call_args.kwargs["retries"] == 2
    assert isinstance(states[-1], StreamCompleted)
    assert states[-1].file_path == file_path


async def test_does_not_fall_back_on_other_downloader_errors(
    tmp_path: Path, mocker: MockerFixture
):
    """Non-403 downloader errors propagate without invoking YDL."""
    patch_httpx_failure(mocker, DownloaderError("Server error", status_code=500))

    download_format = mocker.patch.object(ydl_module._ydl.Downloader, "download_format")

    downloader = StreamDownloader(
        make_stream(),
        tmp_path / "video.download",
        session=make_session(),
    )

    with pytest.raises(DownloaderError, match="Server error"):
        await run(downloader)

    download_format.assert_not_called()


# YDL 403 retry
async def test_ydl_retries_after_403(tmp_path: Path, mocker: MockerFixture):
    """A 403 triggers one more YDL attempt with an impersonate target."""
    file_path = tmp_path / "video.mp4"
    attempts = 0

    def fake_download_format(*_args, **_kwargs):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise DownloaderError("Forbidden", status_code=403)
        return file_path

    mocker.patch.object(
        ydl_module._ydl.Downloader,
        "download_format",
        side_effect=fake_download_format,
    )

    states = await run(make_downloader(tmp_path))

    assert attempts == 2
    assert isinstance(states[-1], StreamCompleted)
    assert states[-1].file_path == file_path


async def test_ydl_propagates_other_errors(tmp_path: Path, mocker: MockerFixture):
    """Errors other than 403 are not retried by the YDL downloader."""
    calls = 0

    def fake_download_format(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        raise DownloaderError("Gone", status_code=410)

    mocker.patch.object(
        ydl_module._ydl.Downloader,
        "download_format",
        side_effect=fake_download_format,
    )

    with pytest.raises(DownloaderError, match="Gone"):
        await run(make_downloader(tmp_path))

    assert calls == 1


# Progress callback
async def test_progress_reports_continuous_download(tmp_path: Path):
    """Continuous progress carries size, speed and elapsed time."""
    downloader = make_downloader(tmp_path)

    [state] = await capture(
        downloader,
        {
            "status": "downloading",
            "downloaded_bytes": 40,
            "total_bytes": 100,
            "speed": 1200.0,
            "elapsed": 2.5,
        },
    )

    assert isinstance(state, StreamContinuous)
    assert state.downloaded_bytes == 40
    assert state.total_bytes == 100
    assert state.speed == 1200.0
    assert state.elapsed == 2.5
    assert state.fraction == pytest.approx(0.4)


async def test_progress_falls_back_to_estimated_total(tmp_path: Path):
    """An estimated total is used when the exact size is unknown."""
    downloader = make_downloader(tmp_path)

    [estimated] = await capture(
        downloader,
        {
            "status": "downloading",
            "downloaded_bytes": 25,
            "total_bytes_estimate": 500,
        },
    )

    assert isinstance(estimated, StreamContinuous)
    assert estimated.total_bytes == 500
    assert estimated.downloaded_bytes == 25


async def test_progress_reports_unknown_total(tmp_path: Path):
    """With no size information the total stays unknown."""
    downloader = make_downloader(tmp_path)

    [state] = await capture(
        downloader,
        {"status": "downloading", "downloaded_bytes": 30},
    )

    assert isinstance(state, StreamContinuous)
    assert state.total_bytes is None
    assert state.fraction is None


async def test_progress_is_monotonic(tmp_path: Path):
    """Out-of-order callbacks never decrease the reported downloaded bytes."""
    downloader = make_downloader(tmp_path)

    first, second = await capture(
        downloader,
        {"status": "downloading", "downloaded_bytes": 80, "total_bytes": 100},
        {"status": "downloading", "downloaded_bytes": 30, "total_bytes": 100},
    )

    assert isinstance(first, StreamContinuous)
    assert isinstance(second, StreamContinuous)
    assert second.downloaded_bytes == 80


async def test_progress_reports_segments(tmp_path: Path):
    """Fragment counters produce segmented progress."""
    downloader = make_downloader(tmp_path)

    [state] = await capture(
        downloader,
        {
            "status": "downloading",
            "downloaded_bytes": 10,
            "total_bytes": 100,
            "fragment_index": 3,
            "fragment_count": 10,
            "speed": 5.0,
            "elapsed": 1.0,
        },
    )

    assert isinstance(state, StreamSegmented)
    assert state.current_segment == 3
    assert state.total_segments == 10
    assert state.downloaded_bytes == 10
    assert state.fraction == pytest.approx(0.3)


async def test_finished_status_completes_progress(tmp_path: Path):
    """The finished hook marks the full size as downloaded."""
    downloader = make_downloader(tmp_path)

    downloading, finished = await capture(
        downloader,
        {"status": "downloading", "downloaded_bytes": 60, "total_bytes": 100},
        {"status": "finished"},
    )

    assert isinstance(downloading, StreamContinuous)
    assert downloading.downloaded_bytes == 60

    assert isinstance(finished, StreamContinuous)
    assert finished.downloaded_bytes == 100
    assert finished.total_bytes == 100
