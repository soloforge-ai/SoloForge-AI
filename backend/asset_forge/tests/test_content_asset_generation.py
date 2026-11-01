from __future__ import annotations

from copy import deepcopy
import hashlib
from io import BytesIO
import json
import socket
import urllib.error
from urllib.parse import parse_qs, urlsplit

from PIL import Image
import pytest

from backend.asset_forge.backend import content_asset_generation


def test_video_asset_quality_gate_accepts_ai_generated_visual() -> None:
    assert content_asset_generation._video_asset_is_publishable(
        {"provider": "pollinations", "mode": "ai_generated"}
    )


def test_video_asset_quality_gate_rejects_local_template() -> None:
    assert not content_asset_generation._video_asset_is_publishable(
        {"provider": "local_template", "mode": "deterministic_fallback"}
    )


def test_finish_asset_blocks_video_local_template_fallback(monkeypatch) -> None:
    calls = []

    def fake_request(method, path, body=None, prefer=None, **kwargs):
        calls.append((method, path, body, prefer))
        return [body] if prefer == "return=representation" else None

    monkeypatch.setattr(
        content_asset_generation,
        "_supabase_request",
        fake_request,
    )

    content_asset_generation._finish_asset(
        {
            "id": "job-1",
            "content_package": {"pipeline_route": "VIDEO"},
        },
        "job-1/cover.png",
        {
            "provider": "local_template",
            "mode": "deterministic_fallback",
            "attempts": [
                {"provider": "pollinations", "result": "failed"},
                {"provider": "local_template", "result": "success"},
            ],
        },
    )

    assert len(calls) == 1
    _, path, body, _ = calls[0]
    assert "status=eq.ASSET_GENERATING" in path
    assert "&content_package=eq." in path
    assert calls[0][3] == "return=representation"
    assert body["status"] == "ASSET_FAILED"
    assert body["qa_status"] == "FAIL"
    assert body["content_package"]["asset_status"] == "FAILED"
    assert body["content_package"]["asset_quality_gate"]["result"] == "FAIL"
    assert "text-card video" in body["error_message"]


def test_finish_asset_allows_ai_visual_for_video(monkeypatch) -> None:
    calls = []

    def fake_request(method, path, body=None, prefer=None, **kwargs):
        calls.append((method, path, body, prefer))
        return None

    monkeypatch.setattr(
        content_asset_generation,
        "_supabase_request",
        fake_request,
    )

    content_asset_generation._finish_asset(
        {
            "id": "job-2",
            "content_package": {"pipeline_route": "VIDEO"},
        },
        "job-2/cover.png",
        {
            "provider": "pollinations",
            "mode": "ai_generated",
            "attempts": [{"provider": "pollinations", "result": "success"}],
        },
    )

    assert len(calls) == 1
    _, _, body, _ = calls[0]
    assert body["status"] == "ASSET_READY"
    assert body["qa_status"] == "PASS"
    assert body["content_package"]["asset_status"] == "READY"



def test_video_asset_quality_gate_accepts_grounded_product_visual() -> None:
    assert content_asset_generation._video_asset_is_publishable(
        {"provider": "product_source", "mode": "product_grounded"}
    )


def test_commercial_asset_uses_grounded_product_image(monkeypatch) -> None:
    calls = {"generated": 0, "downloaded": 0, "finished": 0}

    def fail_generate(*args, **kwargs):
        calls["generated"] += 1
        raise AssertionError("AI generation must not run for grounded commercial product jobs")

    def fake_download(url):
        calls["downloaded"] += 1
        assert url == "https://down-th.img.susercontent.com/product.jpg"
        return b"image-bytes", {
            "provider": "product_source",
            "mode": "product_grounded",
            "provider_version": "product_grounding_v0.1",
            "source_url": url,
            "source_sha256": "abc123",
        }

    monkeypatch.setattr(content_asset_generation, "generate_asset", fail_generate)
    monkeypatch.setattr(
        content_asset_generation,
        "validate_product_grounding",
        lambda package: {
            "canonical_title": "Product",
            "image_urls": ["https://down-th.img.susercontent.com/product.jpg"],
            "identity_status": "LOCKED",
        },
    )
    monkeypatch.setattr(
        content_asset_generation,
        "download_grounded_product_image",
        fake_download,
    )
    monkeypatch.setattr(
        content_asset_generation,
        "stamp_image_bytes",
        lambda data: (data, {"brand_applied": True}),
    )
    monkeypatch.setattr(content_asset_generation, "_upload_asset", lambda *args: None)

    def fake_finish(job, object_path, provider_meta):
        calls["finished"] += 1
        assert object_path == "job-commercial/cover.png"
        assert provider_meta["provider"] == "product_source"
        assert provider_meta["mode"] == "product_grounded"
        assert provider_meta["product_identity_status"] == "LOCKED"

    monkeypatch.setattr(content_asset_generation, "_finish_asset", fake_finish)

    result = content_asset_generation._process_claimed_asset(
        {
            "id": "job-commercial",
            "idea": "Affiliate product post",
            "content_package": {
                "goal": "conversion",
                "pipeline_route": "VIDEO",
                "product_grounding": {
                    "canonical_title": "Product",
                    "image_urls": ["https://down-th.img.susercontent.com/product.jpg"],
                },
            },
        }
    )

    assert result is True
    assert calls == {"generated": 0, "downloaded": 1, "finished": 1}


def test_product_grounding_error_is_not_retried(monkeypatch) -> None:
    calls = []

    def fake_request(method, path, body=None, prefer=None, **kwargs):
        calls.append((method, path, body, prefer))
        return None

    monkeypatch.setattr(content_asset_generation, "_supabase_request", fake_request)

    content_asset_generation._fail_asset(
        {
            "id": "job-grounding-fail",
            "retry_count": 0,
            "content_package": {"goal": "conversion"},
        },
        content_asset_generation.ProductGroundingError("Product image required"),
    )

    assert len(calls) == 1
    _, _, body, _ = calls[0]
    assert body["status"] == "ASSET_FAILED"
    assert body["retry_count"] == 1
    assert body["content_package"]["asset_status"] == "FAILED"
    assert body["content_package"]["product_grounding_status"] == "BLOCKED"


def _source_image(format="PNG", *, color=(31, 73, 127)):
    output = BytesIO()
    Image.new("RGB", (400, 300), color).save(output, format=format)
    return output.getvalue()


@pytest.fixture
def original_offline(monkeypatch):
    """Real preservation/branding/storage helpers, fake REST and storage only."""
    module = content_asset_generation
    monkeypatch.setenv("SUPABASE_URL", "https://offline.invalid")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "offline-only-storage-secret")
    monkeypatch.setattr(socket.socket, "connect", lambda *a, **k: pytest.fail("Network forbidden"))
    state = {
        "row": {"id": "original-job", "status": "ASSET_GENERATING", "idea": "Offline scene",
                "retry_count": 0, "content_package": {"pipeline_route": "VISUAL", "asset_status": "GENERATING",
                    "asset_attempt_id": "a" * 32, "asset_worker_version": module.ASSET_WORKER_VERSION}},
        "source": _source_image(), "objects": {}, "requests": [], "patches": [],
        "provider_calls": 0, "fail": None, "ambiguous": False,
    }

    def hook(name, *args):
        callback = state.pop(name, None)
        if callback is not None:
            callback(*args)

    def database(method, path, body=None, prefer=None):
        assert path.startswith("content_jobs?")
        if method == "PATCH":
            hook("before_patch", path, body)
        query = parse_qs(urlsplit(path).query)
        if query.get("id") != ["eq." + state["row"]["id"]]:
            return []
        if "status" in query and query["status"] != ["eq." + state["row"]["status"]]:
            return []
        if "content_package" in query:
            expected = json.loads(query["content_package"][0].removeprefix("eq."))
            if expected != state["row"]["content_package"]:
                return []
        if "content_package->>byop_principal" in query and state["row"]["content_package"].get("byop_principal"):
            return []
        if "content_package->>asset_attempt_id" in query:
            if query["content_package->>asset_attempt_id"] != ["eq." + str(state["row"]["content_package"].get("asset_attempt_id"))]:
                return []
        if method == "GET":
            return [deepcopy(state["row"])]
        assert method == "PATCH"
        original = (body.get("content_package") or {}).get("original_asset") or {}
        phase = "ready" if body.get("status") == "READY_TO_PUBLISH" else original.get("state")
        failing = state["fail"] is not None and state["fail"] == phase
        if failing and not state["ambiguous"]:
            raise RuntimeError("Offline metadata failure")
        state["patches"].append(deepcopy(body))
        state["row"].update(deepcopy(body))
        committed = deepcopy(state["row"])
        if original.get("state") == "STORED":
            hook("after_stored", body)
        if failing:
            raise RuntimeError("Offline response lost after commit")
        return [committed] if prefer == "return=representation" else None

    class StorageResponse:
        def __init__(self, data, media_type="image/png"):
            self.data = data
            self.headers = {"Content-Type": media_type}
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self, limit=None): return self.data if limit is None else self.data[:limit]

    def storage(request, timeout):
        assert request.full_url.startswith("https://offline.invalid/storage/v1/object/content-assets/")
        path = request.full_url.split("/object/content-assets/", 1)[1]
        state["requests"].append((request.method, path, dict(request.header_items())))
        if request.method == "GET":
            if path not in state["objects"]:
                raise urllib.error.HTTPError(request.full_url, 404, "Missing", {}, None)
            return StorageResponse(*state["objects"][path])
        assert request.method == "POST"
        if state["fail"] == "upload" and "/original/" in path:
            raise TimeoutError("Offline storage outcome unknown")
        if "/derivative/" in path:
            hook("before_derivative_upload", path)
        if state["fail"] == "derivative" and "/derivative/" in path:
            raise TimeoutError("Offline derivative failure")
        if path in state["objects"] and request.get_header("X-upsert") == "false":
            raise urllib.error.HTTPError(request.full_url, 409, "Exists", {}, None)
        state["objects"][path] = (request.data, request.get_header("Content-type"))
        if "/derivative/" in path:
            hook("after_derivative_upload", path)
        return StorageResponse(b"{}")

    def generate(*args, **kwargs):
        state["provider_calls"] += 1
        # The durable marker must exist before even the fake provider is called.
        assert state["row"]["content_package"]["original_asset"]["state"] == "CALL_STARTED"
        if state["fail"] == "provider":
            raise TimeoutError("Offline provider outcome unknown")
        return state["source"], {"provider": "pollinations", "mode": "ai_generated",
                                 "provider_version": "offline-fixture", "attempts": [],
                                 **state.get("provider_metadata", {})}

    real_brand = module.stamp_image_bytes

    def brand(data):
        original = state["row"]["content_package"]["original_asset"]
        assert original["state"] == "STORED"
        assert state["objects"][original["storage_path"]][0] == data
        return real_brand(data)

    monkeypatch.setattr(module, "_supabase_request", database)
    monkeypatch.setattr(module.urllib.request, "urlopen", storage)
    monkeypatch.setattr(module, "generate_asset", generate)
    monkeypatch.setattr(module, "stamp_image_bytes", brand)
    state["database"] = database
    state["generate"] = generate
    return state


@pytest.mark.parametrize("format,mime,extension", [("PNG", "image/png", "png"), ("JPEG", "image/jpeg", "jpg")])
def test_original_bytes_and_mime_survive_branding(original_offline, format, mime, extension):
    state = original_offline
    state["source"] = _source_image(format)
    source = state["source"]
    digest = hashlib.sha256(source).hexdigest()
    assert content_asset_generation._process_claimed_asset(deepcopy(state["row"]))
    package = state["row"]["content_package"]
    original = package["original_asset"]
    path = f"original-job/original/{digest}.{extension}"
    assert original["storage_path"] == path and original["sha256"] == digest
    assert original["source_job_id"] == "original-job" and original["version"] == 1
    assert original["media_type"] == mime and original["byte_length"] == len(source)
    assert state["objects"][path] == (source, mime)
    derivative_path = package["asset_storage_path"]
    derivative, derivative_mime = state["objects"][derivative_path]
    assert derivative != source and derivative_mime == "image/png"
    assert package["asset_source_sha256"] == digest
    assert package["asset_sha256"] == hashlib.sha256(derivative).hexdigest()
    assert derivative_path == f"original-job/derivative/{package['asset_sha256']}.png"
    assert package["brand_applied"] is True
    assert state["row"]["status"] == "READY_TO_PUBLISH"
    assert state["provider_calls"] == 1
    assert [path for method, path, _ in state["requests"] if method == "POST"] == [original["storage_path"], derivative_path]
    assert all(headers["X-upsert"] == "false" for method, _, headers in state["requests"] if method == "POST")
    original_headers = state["requests"][0][2]
    assert original_headers["X-upsert"] == "false"


@pytest.mark.parametrize("failure", ["CALL_STARTED", "provider", "upload", "STORED", "derivative", "ready"])
def test_original_failures_never_publish_or_retry_provider(original_offline, failure):
    state = original_offline
    state["fail"] = failure
    assert not content_asset_generation._process_claimed_asset(deepcopy(state["row"]))
    assert state["row"]["status"] != "READY_TO_PUBLISH"
    assert all(patch.get("status") != "ASSET_QUEUED" for patch in state["patches"])
    calls = state["provider_calls"]
    assert calls == (0 if failure == "CALL_STARTED" else 1)
    # Even an external requeue cannot authorize replay of an ambiguous outcome.
    if state["row"]["content_package"].get("original_asset"):
        state["row"]["status"] = "ASSET_GENERATING"
        state["fail"] = "provider"
        content_asset_generation._process_claimed_asset(deepcopy(state["row"]))
        assert state["provider_calls"] == calls


def test_original_durable_checkpoint_resumes_without_generation(original_offline, monkeypatch):
    state = original_offline
    real_brand = content_asset_generation.stamp_image_bytes
    monkeypatch.setattr(content_asset_generation, "stamp_image_bytes", lambda _: (_ for _ in ()).throw(ValueError("Offline branding failure")))
    assert not content_asset_generation._process_claimed_asset(deepcopy(state["row"]))
    original = deepcopy(state["row"]["content_package"]["original_asset"])
    assert original["state"] == "STORED" and state["provider_calls"] == 1
    # Simulated explicit recovery of this same claimed job, not worker enablement.
    state["row"]["status"] = "ASSET_GENERATING"
    state["row"]["content_package"]["asset_status"] = "GENERATING"
    monkeypatch.setattr(content_asset_generation, "stamp_image_bytes", real_brand)
    assert content_asset_generation._process_claimed_asset(deepcopy(state["row"]))
    assert state["provider_calls"] == 1
    assert state["row"]["content_package"]["original_asset"] == original
    assert sum(method == "POST" and "/original/" in path for method, path, _ in state["requests"]) == 1


@pytest.mark.parametrize("ambiguous_phase", ["CALL_STARTED", "STORED", "ready"])
def test_original_lost_metadata_response_does_not_clobber_committed_state(original_offline, ambiguous_phase):
    state = original_offline
    state.update(fail=ambiguous_phase, ambiguous=True)
    assert not content_asset_generation._process_claimed_asset(deepcopy(state["row"]))
    package = state["row"]["content_package"]
    assert package["original_asset"]["state"] == ("CALL_STARTED" if ambiguous_phase == "CALL_STARTED" else "STORED")
    if ambiguous_phase == "ready":
        assert state["row"]["status"] == "READY_TO_PUBLISH"
        assert package["asset_storage_path"] in state["objects"]
    else:
        assert state["row"]["status"] == "ASSET_GENERATING"
        assert "asset_storage_path" not in package
    assert state["provider_calls"] == (0 if ambiguous_phase == "CALL_STARTED" else 1)


@pytest.mark.parametrize("tamper", ["source_job_id", "storage_path", "sha256", "media_type", "byte_length", "missing", "corrupt", "stored_mime"])
def test_original_recovery_rejects_foreign_missing_or_changed_assets(original_offline, tamper):
    state = original_offline
    assert content_asset_generation._process_claimed_asset(deepcopy(state["row"]))
    original = state["row"]["content_package"]["original_asset"]
    state["row"]["status"] = "ASSET_GENERATING"
    if tamper == "missing":
        del state["objects"][original["storage_path"]]
    elif tamper == "corrupt":
        state["objects"][original["storage_path"]] = (b"changed", "image/png")
    elif tamper == "stored_mime":
        state["objects"][original["storage_path"]] = (state["source"], "text/html")
    else:
        original[tamper] = {"source_job_id": "foreign-job", "storage_path": "foreign-job/cover.png",
                            "sha256": "0" * 64, "media_type": "text/html", "byte_length": 1}[tamper]
    before = len(state["requests"])
    assert not content_asset_generation._process_claimed_asset(deepcopy(state["row"]))
    assert state["provider_calls"] == 1
    assert state["row"]["status"] != "READY_TO_PUBLISH"
    if tamper in {"source_job_id", "storage_path", "sha256", "media_type"}:
        assert len(state["requests"]) == before  # Denied before storage access.


@pytest.mark.parametrize("same", [True, False])
def test_original_duplicate_upload_is_verified_never_overwritten(original_offline, same):
    state = original_offline
    data = state["source"]
    digest = hashlib.sha256(data).hexdigest()
    path = f"original-job/original/{digest}.png"
    existing = data if same else b"foreign-or-corrupt-object"
    state["objects"][path] = (existing, "image/png")
    if same:
        content_asset_generation._upload_asset(data, path, content_type="image/png", upsert=False)
    else:
        with pytest.raises(RuntimeError):
            content_asset_generation._upload_asset(data, path, content_type="image/png", upsert=False)
    assert state["objects"][path][0] == existing
    assert state["provider_calls"] == 0


def test_original_byop_job_cannot_enter_owner_worker_path(original_offline):
    state = original_offline
    state["row"]["content_package"]["byop_principal"] = "member:foreign-fixture"
    assert not content_asset_generation._process_claimed_asset(deepcopy(state["row"]))
    assert not state["patches"] and not state["requests"] and state["provider_calls"] == 0


def test_original_execution_lock_stays_closed(original_offline):
    assert content_asset_generation.generation_execution_authorized() is False
    assert content_asset_generation.process_asset_job("original-job") is False
    assert content_asset_generation.process_assets_once() == 0
    assert not original_offline["patches"] and original_offline["provider_calls"] == 0


def test_explicit_regeneration_retires_reference_without_deleting_original(original_offline):
    state = original_offline
    assert content_asset_generation._process_claimed_asset(deepcopy(state["row"]))
    package = state["row"]["content_package"]
    original = deepcopy(package["original_asset"])
    objects = deepcopy(state["objects"])
    content_asset_generation.retire_original_for_regeneration(package)
    assert "original_asset" not in package and "asset_source_sha256" not in package
    assert package["original_asset_history"] == [original]
    assert state["objects"] == objects


def test_original_path_cannot_use_legacy_upsert(original_offline):
    state = original_offline
    digest = hashlib.sha256(state["source"]).hexdigest()
    with pytest.raises(content_asset_generation.OriginalPersistenceError):
        content_asset_generation._upload_asset(state["source"], f"original-job/original/{digest}.png")
    assert not state["requests"]


def test_original_claim_and_same_job_recovery_do_not_duplicate_dispatch(original_offline):
    state = original_offline
    assert content_asset_generation._process_claimed_asset(deepcopy(state["row"]))
    original = deepcopy(state["row"]["content_package"]["original_asset"])
    state["row"]["status"] = "ASSET_QUEUED"
    claimed = content_asset_generation._claim_asset_job("original-job")
    assert claimed["status"] == "ASSET_GENERATING"
    assert claimed["content_package"]["original_asset"] == original
    assert content_asset_generation._process_claimed_asset(claimed)
    assert state["provider_calls"] == 1
    assert sum(method == "POST" and "/original/" in path for method, path, _ in state["requests"]) == 1


@pytest.mark.parametrize("changed_type", ["ceo", "product"])
def test_original_cannot_be_silently_attached_to_a_different_source_type(original_offline, changed_type):
    state = original_offline
    assert content_asset_generation._process_claimed_asset(deepcopy(state["row"]))
    state["row"]["status"] = "ASSET_GENERATING"
    package = state["row"]["content_package"]
    package["ceo_identity_required" if changed_type == "ceo" else "goal"] = True if changed_type == "ceo" else "conversion"
    before = len(state["requests"])
    assert not content_asset_generation._process_claimed_asset(deepcopy(state["row"]))
    assert state["provider_calls"] == 1 and len(state["requests"]) == before
    assert state["row"]["status"] == "ASSET_FAILED"


def test_original_stale_package_cannot_attach_or_clobber_another_revision(original_offline):
    state = original_offline
    stale = deepcopy(state["row"])
    state["row"]["content_package"]["revision_marker"] = "changed-concurrently"
    current = deepcopy(state["row"])
    assert not content_asset_generation._process_claimed_asset(stale)
    assert state["row"] == current
    assert state["provider_calls"] == 0 and not state["requests"]


@pytest.mark.parametrize("kind", ["invalid", "oversized", "animated"])
def test_original_validation_stops_before_any_storage_or_branding(original_offline, kind):
    state = original_offline
    if kind == "invalid":
        state["source"] = b"not an image"
    elif kind == "oversized":
        state["source"] = b"x" * (20 * 1024 * 1024 + 1)
    else:
        output = BytesIO()
        Image.new("RGB", (10, 10), "red").save(output, format="PNG", save_all=True,
            append_images=[Image.new("RGB", (10, 10), "blue")])
        state["source"] = output.getvalue()
    assert not content_asset_generation._process_claimed_asset(deepcopy(state["row"]))
    assert state["row"]["status"] == "ASSET_FAILED"
    assert not state["requests"] and state["provider_calls"] == 1


@pytest.mark.parametrize("identity", ["missing", "forged", "owner"])
def test_regeneration_cannot_retire_original_before_auth_and_execution_gate(original_offline, monkeypatch, identity):
    from fastapi import BackgroundTasks, HTTPException
    from unittest.mock import Mock
    from backend.asset_forge.backend import content_jobs_api
    from backend import soloforge_session

    owner = "00000000-0000-4000-8000-000000000010"
    monkeypatch.setenv("SOLOFORGE_OWNER_USER_ID", owner)
    monkeypatch.setenv("SOLOFORGE_SESSION_SECRET", "offline-original-session-secret-0123456789")
    monkeypatch.delenv("SOLOFORGE_SESSION_NOT_BEFORE", raising=False)
    job = deepcopy(original_offline["row"])
    job["status"] = "READY_FOR_REVIEW"
    read = Mock(return_value=job)
    retire = Mock(side_effect=AssertionError("Denied regeneration must not change original metadata"))
    monkeypatch.setattr(content_jobs_api, "_get_row", read)
    monkeypatch.setattr(content_jobs_api, "retire_original_for_regeneration", retire)
    header = None if identity == "missing" else "Bearer forged-offline-token"
    if identity == "owner":
        header = "Bearer " + soloforge_session.issue_session(owner).session_id
    tasks = BackgroundTasks()
    with pytest.raises(HTTPException) as error:
        content_jobs_api.regenerate_content_job("original-job", tasks, header)
    assert error.value.status_code == (503 if identity == "owner" else 401)
    assert read.call_count == (1 if identity == "owner" else 0)
    retire.assert_not_called()
    assert not tasks.tasks and not original_offline["requests"]


def _stored_claim(state):
    job = deepcopy(state["row"])
    _, metadata = content_asset_generation._preserved_source(job, state["generate"])
    return job, metadata


def _commit_newer_attempt(state, *, status="READY_TO_PUBLISH"):
    """Deterministic interleaving, not an actual worker or provider execution."""
    image = _source_image(color=(15, 160, 60))
    digest = hashlib.sha256(image).hexdigest()
    path = f"original-job/derivative/{digest}.png"
    state["objects"][path] = (image, "image/png")
    state["row"]["status"] = status
    state["row"]["content_package"].update({
        "asset_attempt_id": "b" * 32, "revision_marker": "newer-committed",
        "asset_storage_path": path, "asset_sha256": digest,
        "asset_status": "READY" if status == "READY_TO_PUBLISH" else "GENERATING",
    })
    return deepcopy(state["row"]), deepcopy(state["objects"][path])


@pytest.mark.parametrize("race_point", ["after_stored", "before_derivative_upload"])
def test_revision_change_between_original_checkpoint_and_derivative_upload(original_offline, race_point):
    state = original_offline
    committed = []
    legacy_bytes = _source_image(color=(190, 60, 20))
    state["objects"]["original-job/cover.png"] = (legacy_bytes, "image/png")
    state[race_point] = lambda *_: committed.append(_commit_newer_attempt(state))
    assert not content_asset_generation._process_claimed_asset(deepcopy(state["row"]))
    current, output = committed[0]
    assert state["row"] == current
    assert state["objects"][current["content_package"]["asset_storage_path"]] == output
    assert state["objects"]["original-job/cover.png"] == (legacy_bytes, "image/png")
    assert state["provider_calls"] == 1
    derivative_posts = [path for method, path, _ in state["requests"] if method == "POST" and "/derivative/" in path]
    assert len(derivative_posts) == (0 if race_point == "after_stored" else 1)
    assert all(headers["X-upsert"] == "false" for method, _, headers in state["requests"] if method == "POST")


def test_stale_finalization_and_failure_cannot_change_newer_committed_revision(original_offline):
    state = original_offline
    stale, metadata = _stored_claim(state)
    metadata["asset_sha256"] = "c" * 64
    current, output = _commit_newer_attempt(state)
    with pytest.raises(content_asset_generation.OriginalPersistenceError):
        content_asset_generation._finish_asset(stale, f"original-job/derivative/{'c' * 64}.png", metadata)
    content_asset_generation._fail_asset(stale, RuntimeError("Late old worker failure"))
    assert state["row"] == current
    assert state["objects"][current["content_package"]["asset_storage_path"]] == output
    assert state["provider_calls"] == 1


def test_reclaim_fences_aba_even_with_other_package_values_identical(original_offline):
    state = original_offline
    stale, metadata = _stored_claim(state)
    old_package = deepcopy(stale["content_package"])
    state["row"]["status"] = "ASSET_QUEUED"
    current = content_asset_generation._claim_asset_job("original-job")
    assert current["status"] == stale["status"] == "ASSET_GENERATING"
    new_package = deepcopy(current["content_package"])
    old_attempt = old_package.pop("asset_attempt_id")
    new_attempt = new_package.pop("asset_attempt_id")
    assert old_attempt != new_attempt and old_package == new_package
    before = len(state["requests"])
    with pytest.raises(content_asset_generation.OriginalPersistenceError):
        content_asset_generation._preserved_source(stale, state["generate"])
    with pytest.raises(content_asset_generation.OriginalPersistenceError):
        content_asset_generation._checkpoint_original(stale, old_package["original_asset"])
    metadata["asset_sha256"] = "c" * 64
    with pytest.raises(content_asset_generation.OriginalPersistenceError):
        content_asset_generation._finish_asset(stale, f"original-job/derivative/{'c' * 64}.png", metadata)
    content_asset_generation._fail_asset(stale, RuntimeError("Stale failure"))
    assert state["row"] == current and len(state["requests"]) == before
    assert content_asset_generation._process_claimed_asset(current)
    assert state["row"]["content_package"]["asset_attempt_id"] == new_attempt
    assert state["provider_calls"] == 1


@pytest.mark.parametrize("new_status", ["ASSET_GENERATING", "READY_TO_PUBLISH"])
def test_video_quality_failure_cannot_overwrite_another_attempt(original_offline, new_status):
    state = original_offline
    state["row"]["content_package"]["pipeline_route"] = "VIDEO"
    state["provider_metadata"] = {"provider": "local_template", "mode": "deterministic_fallback"}
    committed = []
    state["after_derivative_upload"] = lambda *_: committed.append(_commit_newer_attempt(state, status=new_status))
    assert not content_asset_generation._process_claimed_asset(deepcopy(state["row"]))
    current, output = committed[0]
    assert state["row"] == current
    assert state["objects"][current["content_package"]["asset_storage_path"]] == output
    assert state["provider_calls"] == 1
    assert all(patch.get("status") != "ASSET_FAILED" for patch in state["patches"])


def test_video_quality_failure_requires_persistence_acknowledgement(original_offline, monkeypatch):
    state = original_offline
    job, metadata = _stored_claim(state)
    job["content_package"]["pipeline_route"] = "VIDEO"
    metadata.update(provider="local_template", mode="deterministic_fallback", asset_sha256="c" * 64)
    calls = []

    def unacknowledged(method, path, body=None, prefer=None):
        calls.append((method, path, prefer))
        return []

    monkeypatch.setattr(content_asset_generation, "_supabase_request", unacknowledged)
    with pytest.raises(content_asset_generation.OriginalPersistenceError):
        content_asset_generation._finish_asset(job, f"original-job/derivative/{'c' * 64}.png", metadata)
    assert len(calls) == 1 and calls[0][0] == "PATCH"
    assert "content_package=eq." in calls[0][1] and "asset_attempt_id=eq." in calls[0][1]
    assert calls[0][2] == "return=representation"


def test_uploaded_derivative_without_metadata_commit_is_not_attached(original_offline):
    state = original_offline
    state["fail"] = "ready"
    assert not content_asset_generation._process_claimed_asset(deepcopy(state["row"]))
    package = state["row"]["content_package"]
    assert package["original_asset"]["state"] == "STORED"
    assert "asset_storage_path" not in package
    assert state["row"]["status"] == "ASSET_FAILED"
    paths = [path for path in state["objects"] if "/derivative/" in path]
    assert len(paths) == 1
    assert paths[0] == f"original-job/derivative/{hashlib.sha256(state['objects'][paths[0]][0]).hexdigest()}.png"
    assert state["provider_calls"] == 1


def _admitted_regeneration(state, monkeypatch):
    """Test-only admission; real owner validation, no task is ever executed."""
    from unittest.mock import Mock
    from backend.asset_forge.backend import content_jobs_api
    from backend import soloforge_session

    owner = "00000000-0000-4000-8000-000000000010"
    monkeypatch.setenv("SOLOFORGE_OWNER_USER_ID", owner)
    monkeypatch.setenv("SOLOFORGE_SESSION_SECRET", "offline-original-session-secret-0123456789")
    monkeypatch.delenv("SOLOFORGE_SESSION_NOT_BEFORE", raising=False)
    monkeypatch.setattr(content_jobs_api, "require_generation_execution", lambda: None)
    monkeypatch.setattr(content_jobs_api, "_supabase_request", state["database"])
    generation = Mock(side_effect=AssertionError("Queued generation must never run"))
    monkeypatch.setattr(content_jobs_api, "process_selected_job", generation)
    return content_jobs_api, "Bearer " + soloforge_session.issue_session(owner).session_id, generation


def test_two_regeneration_requests_cannot_retire_the_same_original_twice(original_offline, monkeypatch):
    from fastapi import BackgroundTasks, HTTPException

    state = original_offline
    _stored_claim(state)
    state["row"]["status"] = "READY_FOR_REVIEW"
    snapshot = deepcopy(state["row"])
    api, header, generation = _admitted_regeneration(state, monkeypatch)
    # Both requests read this same revision before the first conditional write.
    monkeypatch.setattr(api, "_get_row", lambda _: deepcopy(snapshot))
    first, second = BackgroundTasks(), BackgroundTasks()
    result = api.regenerate_content_job("original-job", first, header)
    committed = deepcopy(state["row"])
    with pytest.raises(HTTPException) as error:
        api.regenerate_content_job("original-job", second, header)
    assert error.value.status_code == 409 and state["row"] == committed
    package = result["content_package"]
    assert "original_asset" not in package
    assert package["original_asset_history"] == [snapshot["content_package"]["original_asset"]]
    assert package["asset_attempt_id"] != snapshot["content_package"]["asset_attempt_id"]
    assert len(first.tasks) == 1 and not second.tasks
    generation.assert_not_called()
    assert state["provider_calls"] == 1


def test_regeneration_cas_rejects_an_ownership_boundary_change(original_offline, monkeypatch):
    from fastapi import BackgroundTasks, HTTPException

    state = original_offline
    _stored_claim(state)
    state["row"]["status"] = "READY_FOR_REVIEW"
    snapshot = deepcopy(state["row"])
    api, header, generation = _admitted_regeneration(state, monkeypatch)
    monkeypatch.setattr(api, "_get_row", lambda _: deepcopy(snapshot))
    committed = []

    def change_boundary(path, body):
        assert "content_package->>byop_principal=is.null" in path
        state["row"]["content_package"]["byop_principal"] = "member:foreign-fixture"
        committed.append(deepcopy(state["row"]))

    state["before_patch"] = change_boundary
    tasks = BackgroundTasks()
    with pytest.raises(HTTPException) as error:
        api.regenerate_content_job("original-job", tasks, header)
    assert error.value.status_code == 409
    assert state["row"] == committed[0] and not tasks.tasks
    assert "original_asset" in state["row"]["content_package"]
    generation.assert_not_called()


def test_ambiguous_provider_marker_survives_reclaim_without_replay(original_offline):
    state = original_offline
    state["fail"] = "provider"
    assert not content_asset_generation._process_claimed_asset(deepcopy(state["row"]))
    marker = deepcopy(state["row"]["content_package"]["original_asset"])
    old_attempt = state["row"]["content_package"]["asset_attempt_id"]
    state["row"]["status"] = "ASSET_QUEUED"
    state["fail"] = None
    reclaimed = content_asset_generation._claim_asset_job("original-job")
    assert reclaimed["content_package"]["asset_attempt_id"] != old_attempt
    assert not content_asset_generation._process_claimed_asset(reclaimed)
    assert state["row"]["content_package"]["original_asset"] == marker
    assert state["row"]["status"] == "ASSET_FAILED"
    assert state["provider_calls"] == 1 and not state["requests"]


def test_original_checkpoint_rejects_unfenced_claim(original_offline):
    state = original_offline
    del state["row"]["content_package"]["asset_attempt_id"]
    with pytest.raises(content_asset_generation.OriginalPersistenceError):
        content_asset_generation._checkpoint_original(deepcopy(state["row"]), {
            "version": 1, "state": "CALL_STARTED", "source_job_id": "original-job",
        })
    assert not state["patches"] and state["provider_calls"] == 0
