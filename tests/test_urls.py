import pytest

from app.core.exceptions import InvalidUrlError
from app.core.urls import candidate_media_urls, validate_media_url, youtube_video_id


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "http://youtu.be/dQw4w9WgXcQ",
        "https://www.tiktok.com/@user/video/123",
        "https://www.facebook.com/watch/?v=29253142170",
        "https://www.instagram.com/reel/AbCdEfGhIjk/",
        "https://172.15.0.1/video.mp4",
    ],
)
def test_accepts_public_urls(url):
    assert validate_media_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/a.mp3",
        "javascript:alert(1)",
        "http://localhost/secret",
        "http://127.0.0.1/x",
        "https://10.0.0.8/x",
        "http://192.168.1.10/x",
        "http://169.254.1.1/x",
        "http://172.16.0.1/x",
        "http://172.31.255.1/x",
        "http://[::1]/x",
        "http://[fc00::1]/x",
        "http://[fe80::1]/x",
        "http://[::ffff:127.0.0.1]/x",
        "http://2130706433/x",
        "not-a-url",
        "",
    ],
)
def test_rejects_unsafe_urls(url):
    with pytest.raises(InvalidUrlError):
        validate_media_url(url)


def test_youtube_id_only_from_youtube_hosts():
    assert youtube_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert youtube_video_id("https://youtu.be/dQw4w9WgXcQ?si=abc") == "dQw4w9WgXcQ"
    assert youtube_video_id("https://www.youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert youtube_video_id("https://www.facebook.com/watch/?v=29253142170") is None
    assert youtube_video_id("https://www.facebook.com/reel/29253142170") is None


def test_numeric_youtube_id_adds_facebook_candidates():
    url = "https://www.youtube.com/watch?v=29253142170"
    candidates = candidate_media_urls(url)
    assert candidates[0] == url
    assert "https://www.facebook.com/watch/?v=29253142170" in candidates
    assert "https://www.facebook.com/reel/29253142170" in candidates
    assert candidate_media_urls("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    ]
    assert candidate_media_urls("https://www.facebook.com/watch/?v=29253142170") == [
        "https://www.facebook.com/watch/?v=29253142170"
    ]
