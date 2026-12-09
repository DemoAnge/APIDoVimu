from app.services.downloader import is_skippable_caption_error
from app.services.extractor import extraction_message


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


def test_extraction_message_maps_unavailable_and_facebook():
    url = "https://www.youtube.com/watch?v=29253142170"
    assert "no está disponible" in extraction_message(
        RuntimeError("ERROR: [youtube] 29253142170: This video is unavailable"),
        url,
    )
    facebook = "https://www.facebook.com/watch/?v=29253142170"
    message = extraction_message(
        RuntimeError("ERROR: [facebook] 29253142170: No video found"),
        facebook,
    )
    assert "facebook.com" in message
    assert "video público" in message
