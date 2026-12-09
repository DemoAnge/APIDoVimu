from app.services.inspect_cache import InspectCache


def test_cache_recovers_rewritten_youtube_url():
    cache = InspectCache()
    info = {
        "id": "29253142170",
        "title": "Clip",
        "webpage_url": "https://www.facebook.com/watch/?v=29253142170",
        "original_url": "https://www.facebook.com/share/v/abc123xyz/",
    }
    source = "https://www.facebook.com/share/v/abc123xyz/"
    cache.put(source, info)

    hit = cache.get("https://www.youtube.com/watch?v=29253142170")
    assert hit is not None
    working_url, stored = hit
    assert working_url == source
    assert stored["id"] == "29253142170"

    watch_hit = cache.get("https://www.facebook.com/watch/?v=29253142170")
    assert watch_hit is not None
    assert watch_hit[0] == source


def test_cache_miss_for_unknown_id():
    cache = InspectCache()
    assert cache.get("https://www.youtube.com/watch?v=dQw4w9WgXcQ") is None
