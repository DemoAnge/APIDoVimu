import time

from tests.fakes import FAKE_PLAYLIST_INFO, FAKE_VIDEO_INFO, FakeExtractor, FailingExtractor


def test_root_and_health(client):
    root = client.get("/")
    assert root.status_code == 200
    assert root.json()["name"] == "DoVimu API"
    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["ffmpeg"] is True


def test_inspect_video(client):
    response = client.post(
        "/api/v1/media/inspect",
        json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["title"] == "Never Gonna Give You Up"
    assert body["video"][0]["id"] == "video:best"
    assert body["video"][0]["recommended"] is True
    assert body["video"][0]["label"] == "Original (1920×1080)"
    assert body["video"][0]["width"] == 1920
    assert body["video"][0]["height"] == 1080
    assert any(item["id"] == "video:720" for item in body["video"])
    assert any(item["id"] == "audio:mp3:192" for item in body["audio"])


def test_inspect_without_ffmpeg_hides_dash_and_mp3(client):
    client.app.state.ffmpeg_available = False
    response = client.post(
        "/api/v1/media/inspect",
        json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    )
    body = response.json()
    assert [item["id"] for item in body["video"]] == ["video:best"]
    assert body["video"][0]["height"] == 360
    assert not any(item["id"].startswith("audio:mp3") for item in body["audio"])


def test_inspect_rejects_localhost(client):
    response = client.post("/api/v1/media/inspect", json={"url": "http://127.0.0.1/video.mp4"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_URL"


def test_inspect_extraction_error(client):
    client.app.state.extractor = FailingExtractor()
    response = client.post(
        "/api/v1/media/inspect",
        json={"url": "https://www.youtube.com/watch?v=nope"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "EXTRACTION_FAILED"


def test_inspect_playlist(client):
    client.app.state.extractor = FakeExtractor(info=FAKE_PLAYLIST_INFO)
    response = client.post(
        "/api/v1/media/inspect",
        json={"url": "https://www.youtube.com/playlist?list=PLtest", "playlist": True},
    )
    body = response.json()
    assert body["is_playlist"] is True
    assert len(body["entries"]) == 2


def test_download_job_and_file(client):
    started = client.post(
        "/api/v1/media/download",
        json={
            "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "quality_id": "video:720",
        },
    )
    assert started.status_code == 202, started.text
    job_id = started.json()["job_id"]

    body = None
    for _ in range(80):
        polled = client.get(f"/api/v1/jobs/{job_id}")
        assert polled.status_code == 200
        body = polled.json()
        if body["status"] in {"ready", "failed"}:
            break
        time.sleep(0.05)

    assert body is not None
    assert body["status"] == "ready", body
    assert body["progress"] == 100
    assert body["download_url"] == f"/api/v1/jobs/{job_id}/file"

    file_response = client.get(f"/api/v1/jobs/{job_id}/file")
    assert file_response.status_code == 200
    assert file_response.content == b"fake-media-bytes"
    assert "attachment" in file_response.headers.get("content-disposition", "")


def test_download_reuses_inspect_when_client_rewrites_to_youtube(client):
    facebook_info = {
        **FAKE_VIDEO_INFO,
        "id": "29253142170",
        "extractor": "facebook",
        "extractor_key": "Facebook",
        "webpage_url": "https://www.facebook.com/watch/?v=29253142170",
        "original_url": "https://www.facebook.com/share/v/abc123xyz/",
    }
    client.app.state.extractor = FakeExtractor(info=facebook_info)
    inspected = client.post(
        "/api/v1/media/inspect",
        json={"url": "https://www.facebook.com/share/v/abc123xyz/"},
    )
    assert inspected.status_code == 200, inspected.text
    assert inspected.json()["media_id"] == "29253142170"
    client.app.state.extractor = FailingExtractor()
    started = client.post(
        "/api/v1/media/download",
        json={
            "url": "https://www.youtube.com/watch?v=29253142170",
            "quality_id": "video:best",
        },
    )
    assert started.status_code == 202, started.text


def test_download_unknown_quality(client):
    response = client.post(
        "/api/v1/media/download",
        json={
            "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "quality_id": "video:2160",
        },
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "QUALITY_NOT_AVAILABLE"


def test_job_not_found(client):
    response = client.get("/api/v1/jobs/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "JOB_NOT_FOUND"


def test_search(client):
    response = client.get("/api/v1/search", params={"q": "never gonna"})
    assert response.status_code == 200
    body = response.json()
    assert body["results"][0]["title"].startswith("Never")


def test_validation_error_shape(client):
    response = client.post("/api/v1/media/inspect", json={})
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert "message" in body["error"]


def test_unknown_route_error_shape(client):
    response = client.get("/nope")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_api_key_rejected(client):
    settings = client.app.state.settings
    previous = settings.api_key
    settings.api_key = "secret"
    try:
        response = client.post(
            "/api/v1/media/inspect",
            json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
        )
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHORIZED"
    finally:
        settings.api_key = previous


def test_health_sets_request_id(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers.get("X-Request-ID")


def test_cancel_ready_job_deletes_file(client):
    started = client.post(
        "/api/v1/media/download",
        json={
            "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "quality_id": "video:720",
        },
    )
    job_id = started.json()["job_id"]
    body = None
    for _ in range(80):
        body = client.get(f"/api/v1/jobs/{job_id}").json()
        if body["status"] in {"ready", "failed"}:
            break
        time.sleep(0.05)
    assert body is not None
    assert body["status"] == "ready"
    deleted = client.delete(f"/api/v1/jobs/{job_id}")
    assert deleted.status_code == 204
    missing = client.get(f"/api/v1/jobs/{job_id}/file")
    assert missing.status_code == 409
