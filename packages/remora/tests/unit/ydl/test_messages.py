import contextlib
import io

import pytest
from yt_dlp import YoutubeDL
from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.networking.common import Response
from yt_dlp.networking.exceptions import HTTPError
from yt_dlp.utils import (
    DownloadError,
    ExistingVideoReached,
    ExtractorError,
    MaxDownloadsReached,
    RejectedVideoReached,
)

from remora._ydl.messages import extract_status_code, sanitize_ydl_error


def _http_error(status: int) -> HTTPError:
    response = Response(
        fp=io.BytesIO(b""),
        url="https://example.com/video",
        headers={},
        status=status,
    )
    return HTTPError(response)


class _ExampleIE(InfoExtractor):
    _VALID_URL = r"https?://example\.com/(?P<id>.+)"
    IE_NAME = "example"

    def _real_extract(self, url):
        raise AssertionError("Not implemented")

    def check_blocked(self, content: str) -> None:
        self._InfoExtractor__check_blocked(content)  # type: ignore


def _download_error(source: ExtractorError) -> DownloadError:
    """Wrap an ExtractorError the same way YoutubeDL.report_error does."""
    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        ydl = YoutubeDL({"quiet": True})
        with pytest.raises(DownloadError) as exc_info:
            ydl.report_error(str(source))
    return exc_info.value


def _download_error_from_exception(exc: Exception) -> DownloadError:
    """Raise a DownloadError from an active exception, like YoutubeDL.trouble."""
    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        ydl = YoutubeDL({"quiet": True})
        try:
            raise exc
        except type(exc):
            with pytest.raises(DownloadError) as exc_info:
                ydl.report_error(str(exc))
    return exc_info.value


def test_sanitize_extractor_error_uses_orig_msg():
    error = ExtractorError(
        "Video unavailable",
        ie="youtube",
        video_id="dQw4w9WgXcQ",
    )
    assert sanitize_ydl_error(error) == "Video unavailable."


def test_sanitize_generic_message_and_capitalization():
    error = ExtractorError("something went wrong", expected=True)
    assert sanitize_ydl_error(error) == "Something went wrong."


def test_sanitize_keeps_existing_punctuation():
    error = ExtractorError("Is this thing on?", expected=True)
    assert sanitize_ydl_error(error) == "Is this thing on?"


def test_sanitize_empty_message_returns_default():
    error = ExtractorError("", expected=True)
    assert sanitize_ydl_error(error) == "An unknown extraction error occurred."


def test_sanitize_removes_error_prefix_and_boilerplate():
    source = ExtractorError(
        "Video unavailable",
        ie="generic",
        video_id="some_id",
    )
    error = _download_error(source)
    assert str(error).startswith("ERROR: [generic] some_id: Video unavailable")
    assert "please report this issue" in str(error)
    assert sanitize_ydl_error(error) == "Video unavailable."


def test_sanitize_removes_cookie_hint_from_login_error():
    ydl = YoutubeDL({"quiet": True})
    with pytest.raises(ExtractorError) as exc_info:
        _ExampleIE(ydl).raise_login_required()
    error = exc_info.value
    assert "Use --cookies-from-browser or --cookies" in error.orig_msg
    assert (
        sanitize_ydl_error(error)
        == "This video is only available for registered users."
    )


def test_sanitize_removes_caused_by_suffix():
    source = ExtractorError(
        "Unable to download",
        ie="generic",
        video_id="some_id",
        cause=_http_error(403),
        expected=True,
    )
    error = _download_error(source)
    assert "(caused by <HTTPError 403: Forbidden>)" in str(error)
    assert sanitize_ydl_error(error) == "Unable to download."


@pytest.mark.parametrize(
    ("reached_error", "expected"),
    [
        (
            MaxDownloadsReached(),
            "Maximum number of downloads reached.",
        ),
        (
            ExistingVideoReached(),
            "Encountered a video that is already in the archive.",
        ),
        (
            RejectedVideoReached(),
            "Encountered a video that did not match filter.",
        ),
    ],
)
def test_sanitize_removes_flag_from_cancelled_download(
    reached_error: Exception, expected: str
):
    assert "--" in str(reached_error)
    assert sanitize_ydl_error(reached_error) == expected  # type: ignore


def test_sanitize_removes_with_flag_parenthetical():
    ydl = YoutubeDL({"quiet": True})
    ie = _ExampleIE(ydl)
    with pytest.raises(ExtractorError) as exc_info:
        ie.check_blocked("<title>The URL you requested has been blocked</title>")
    error = exc_info.value
    assert "(with --proxy)" in error.orig_msg
    assert sanitize_ydl_error(error) == (
        "Access to this webpage has been blocked by Indian censorship. "
        "Use a VPN or proxy server to route around it."
    )


def test_sanitize_strips_trailing_punctuation():
    error = ExtractorError("Bad request,,:;", expected=True)
    assert sanitize_ydl_error(error) == "Bad request."


def test_extract_status_code_from_extractor_error_cause():
    error = ExtractorError("failed", cause=_http_error(404))
    assert extract_status_code(error) == 404


def test_extract_status_code_from_extractor_error_without_http_cause():
    error = ExtractorError("failed", cause=ValueError("other"))
    assert extract_status_code(error) is None


def test_extract_status_code_from_download_error_http_error():
    error = _download_error_from_exception(_http_error(403))
    assert extract_status_code(error) == 403


def test_extract_status_code_from_download_error_extractor_error():
    inner = ExtractorError("failed", cause=_http_error(429))
    error = _download_error_from_exception(inner)
    assert extract_status_code(error) == 429


def test_extract_status_code_from_download_error_other_exception():
    error = _download_error_from_exception(ValueError("boom"))
    assert extract_status_code(error) is None


def test_extract_status_code_from_download_error_without_exc_info():
    error = DownloadError("failed")
    assert extract_status_code(error) is None
