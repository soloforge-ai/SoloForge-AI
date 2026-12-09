from io import BytesIO
import json
from urllib.error import HTTPError

import pytest

from backend import final_render, private_storage, storage_media


@pytest.fixture(autouse=True)
def storage_environment(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://project.example.test")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "offline-storage-fixture")


@pytest.mark.parametrize("prefix", [
    "",
    "/storage/v1",
    "https://project.example.test/storage/v1",
])
def test_signing_returns_only_the_requested_object(monkeypatch, prefix):
    resource = "/object/sign/content-assets/job/sample%20image.png"

    def open_request(request, *, timeout):
        assert timeout == 30 and request.get_method() == "POST"
        assert request.full_url == f"https://project.example.test/storage/v1{resource}"
        assert request.get_header("Authorization") == "Bearer offline-storage-fixture"
        assert request.get_header("X-upsert") is None
        assert json.loads(request.data) == {"expiresIn": 300}
        return BytesIO(json.dumps({
            "signedURL": prefix + resource.replace("%20", " ") + "?token=sample",
        }).encode())

    monkeypatch.setattr(private_storage, "_open", open_request)
    assert private_storage.signed_storage_url("content-assets", "job/sample image.png", 10) == (
        f"https://project.example.test/storage/v1{resource}?token=sample"
    )


@pytest.mark.parametrize("link", [
    "https://other-project.example.test/storage/v1/object/sign/content-assets/job/source.png?token=x",
    "/object/sign/content-assets/other-job/source.png?token=x",
    "/object/sign/content-assets/job/source.png",
])
def test_invalid_signed_response_fails_closed(monkeypatch, link):
    monkeypatch.setattr(private_storage, "_open", lambda *args, **kwargs:
                        BytesIO(json.dumps({"signedUrl": link}).encode()))
    with pytest.raises(private_storage.StorageUnavailable, match="Could not create signed media URL"):
        private_storage.signed_storage_url("content-assets", "job/source.png")


def test_signing_denies_redirect(monkeypatch):
    def redirect(request, *, timeout):
        raise HTTPError(request.full_url, 302, "redirect", {"Location": "https://other.example.test"}, BytesIO())

    monkeypatch.setattr(private_storage, "_open", redirect)
    with pytest.raises(private_storage.StorageUnavailable):
        private_storage.signed_storage_url("content-assets", "job/source.png")
    assert private_storage._NoRedirect().redirect_request(None, None, 302, "", {}, "https://other.example.test") is None


def test_content_preview_and_final_video_keep_job_and_expiry_boundaries(monkeypatch):
    calls = []

    def signer(bucket, name, expires_in=1200, *, minimum=300):
        calls.append((bucket, name, expires_in, minimum))
        return "signed"

    def get_job(method, path):
        assert method == "GET"
        assert "status=eq.READY_TO_PUBLISH" in path
        assert "content_package->>byop_principal=is.null" in path
        assert "content_package->>local_promo=is.null" in path
        return [{"video_storage_path": "job/final.mp4"}]

    monkeypatch.setattr(final_render, "signed_storage_url", signer)
    monkeypatch.setattr(final_render, "_supabase_request", get_job)
    monkeypatch.setattr(storage_media, "signed_storage_url", signer)
    assert storage_media.media_urls_for_job({
        "content_package": {"asset_storage_path": "job/source.png"},
    }) == ["signed"]
    assert storage_media.media_urls_for_job({
        "content_package": {"pipeline_route": "VIDEO", "asset_storage_path": "job/source.png"},
    }) == []
    assert final_render.create_signed_video_url("job", expires_in=10) == "signed"
    assert calls == [
        ("content-assets", "job/source.png", 1200, 300),
        ("content-video", "job/final.mp4", 10, 60),
    ]
