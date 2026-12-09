from app.services.downloader import is_skippable_caption_error


def test_subtitle_429_is_skippable():
    assert is_skippable_caption_error(
        "ERROR: Unable to download video subtitles for 'en': HTTP Error 429: Too Many Requests"
    )


def test_missing_subtitles_are_skippable():
    assert is_skippable_caption_error("There are no subtitles for the requested languages")
    assert is_skippable_caption_error("Unable to download video subtitles for 'es'")


def test_media_429_is_not_skippable():
    assert not is_skippable_caption_error("Unable to download webpage: HTTP Error 429: Too Many Requests")
    assert not is_skippable_caption_error("HTTP Error 403: Forbidden")
