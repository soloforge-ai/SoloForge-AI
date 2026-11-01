"""Generate the first publishable visual asset for routed SoloForge content jobs."""

from __future__ import annotations

from backend.execution_policy import generation_execution_authorized

import asyncio
import hashlib
from io import BytesIO
from datetime import datetime, timezone
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any

from PIL import Image

from backend.asset_provider import CharacterAssetError, generate_asset, requires_ceo_asset_review
from backend.branding import stamp_image_bytes
from backend.product_grounding import (
    ProductGroundingError,
    download_grounded_product_image,
    is_commercial_product_job,
    validate_product_grounding,
)
from backend.shared_supabase import supabase_request as _supabase_request


ASSET_BUCKET = "content-assets"
ASSET_WORKER_VERSION = "content_asset_v0.2"
_MAX_ORIGINAL_BYTES = 20 * 1024 * 1024


class OriginalPersistenceError(RuntimeError):
    """An original/dispatch outcome needs reconciliation, never provider replay."""


def _package_filter(package: dict[str, Any]) -> str:
    return urllib.parse.quote(json.dumps(package, separators=(",", ":")), safe="")


def _claimed_filter(job: dict[str, Any]) -> str:
    package = dict(job.get("content_package") or {})
    path = (f"content_jobs?id=eq.{urllib.parse.quote(str(job['id']), safe='')}"
            "&status=eq.ASSET_GENERATING&content_package->>byop_principal=is.null"
            f"&content_package=eq.{_package_filter(package)}")
    attempt = package.get("asset_attempt_id")
    if attempt is not None:
        path += f"&content_package->>asset_attempt_id=eq.{urllib.parse.quote(str(attempt), safe='')}"
    return path


def _persist_claimed(job: dict[str, Any], body: dict[str, Any]) -> None:
    try:
        rows = _supabase_request("PATCH", _claimed_filter(job), body=body,
                                 prefer="return=representation") or []
        if not rows:
            raise ValueError("Asset attempt no longer owns the job")
    except Exception as exc:
        raise OriginalPersistenceError("Asset attempt persistence was not acknowledged") from exc


def _validated_attempt(job: dict[str, Any]) -> str:
    attempt = (job.get("content_package") or {}).get("asset_attempt_id")
    if not isinstance(attempt, str) or not re.fullmatch(r"[0-9a-f]{32}", attempt):
        raise OriginalPersistenceError("Original persistence requires a fenced claim")
    return attempt


def _assert_active_attempt(job: dict[str, Any]) -> None:
    _validated_attempt(job)
    rows = _supabase_request("GET", _claimed_filter(job) + "&select=id&limit=1") or []
    if not rows:
        raise OriginalPersistenceError("Asset attempt is stale")


def _original_path(job_id: str, digest: str, extension: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", job_id):
        raise OriginalPersistenceError("Invalid original source job")
    return f"{job_id}/original/{digest}.{extension}"


def _original_info(data: bytes) -> tuple[str, str]:
    if not data or len(data) > _MAX_ORIGINAL_BYTES:
        raise OriginalPersistenceError("Original image exceeds the storage limit")
    try:
        with Image.open(BytesIO(data)) as image:
            formats = {"PNG": ("image/png", "png"), "JPEG": ("image/jpeg", "jpg"),
                       "WEBP": ("image/webp", "webp")}
            if image.format not in formats or image.width * image.height > 16_000_000 or getattr(image, "n_frames", 1) != 1:
                raise ValueError("Unsupported original image")
            result = formats[image.format]
            image.verify()
            return result
    except Exception as exc:
        raise OriginalPersistenceError("Original image validation failed") from exc


def _download_original(path: str, *, media_type: str) -> bytes:
    base_url = _required_env("SUPABASE_URL").rstrip("/")
    secret_key = _required_env("SUPABASE_SECRET_KEY")
    request = urllib.request.Request(
        f"{base_url}/storage/v1/object/{ASSET_BUCKET}/{urllib.parse.quote(path, safe='/')}",
        headers={"apikey": secret_key, "Authorization": f"Bearer {secret_key}"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            stored_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if stored_type != media_type:
                raise ValueError("Original storage MIME changed")
            data = response.read(_MAX_ORIGINAL_BYTES + 1)
        if len(data) > _MAX_ORIGINAL_BYTES:
            raise ValueError("Original is too large")
        return data
    except Exception as exc:
        raise OriginalPersistenceError("Original storage read failed") from exc


def _checkpoint_original(job: dict[str, Any], original: dict[str, Any]) -> None:
    _validated_attempt(job)
    previous = dict(job.get("content_package") or {})
    package = {**previous, "original_asset": original}
    _persist_claimed(job, {"content_package": package, "updated_at": _now()})
    job["content_package"] = package


def _preserved_source(job: dict[str, Any], generate) -> tuple[bytes, dict[str, object]]:
    """Same-job recovery only. No caller-supplied path or cross-job attachment."""
    if job.get("status") != "ASSET_GENERATING":
        raise OriginalPersistenceError("Original persistence requires a claimed job")
    _assert_active_attempt(job)
    original = (job.get("content_package") or {}).get("original_asset")
    if original is not None:
        if not isinstance(original, dict) or original.get("version") != 1 or original.get("source_job_id") != str(job["id"]):
            raise OriginalPersistenceError("Original belongs to a different source job")
        if original.get("state") != "STORED":
            raise OriginalPersistenceError("Provider outcome requires manual reconciliation")
        digest = original.get("sha256")
        media_type = original.get("media_type")
        extension = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}.get(media_type)
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest) or extension is None:
            raise OriginalPersistenceError("Invalid original descriptor")
        if original.get("storage_path") != _original_path(str(job["id"]), digest, extension):
            raise OriginalPersistenceError("Original storage path is not job-bound")
        data = _download_original(original["storage_path"], media_type=media_type)
        if (hashlib.sha256(data).hexdigest() != digest or len(data) != original.get("byte_length")
                or _original_info(data)[0] != media_type):
            raise OriginalPersistenceError("Stored original does not match its descriptor")
        return data, dict(original.get("provider_metadata") or {})

    # Commit before dispatch: a crash/timeout must not be mistaken for permission
    # to call the provider again. This does not unlock generation execution.
    _checkpoint_original(job, {"version": 1, "state": "CALL_STARTED",
                              "source_job_id": str(job["id"]), "started_at": _now()})
    try:
        data, metadata = generate()
        media_type, extension = _original_info(data)
        digest = hashlib.sha256(data).hexdigest()
        path = _original_path(str(job["id"]), digest, extension)
        _assert_active_attempt(job)
        _upload_asset(data, path, content_type=media_type, upsert=False)
        original = {"version": 1, "state": "STORED", "source_job_id": str(job["id"]),
                    "storage_path": path, "sha256": digest, "media_type": media_type,
                    "byte_length": len(data), "stored_at": _now(),
                    "provider_metadata": {key: metadata[key] for key in
                        ("provider", "mode", "provider_version", "attempts") if key in metadata}}
        _checkpoint_original(job, original)
        return data, metadata
    except Exception as exc:
        raise OriginalPersistenceError("Original outcome requires manual reconciliation") from exc


def retire_original_for_regeneration(package: dict[str, Any]) -> None:
    """Explicit regeneration starts a new source version; retain old references."""
    original = package.pop("original_asset", None)
    if original is not None:
        package["original_asset_history"] = [*package.get("original_asset_history", []), original]
    package.pop("asset_source_sha256", None)
    if original is not None or "asset_attempt_id" in package or (
        not requires_ceo_asset_review(package) and not is_commercial_product_job(package)
    ):
        # Also fence SELECTED -> SELECTED regeneration races with no original.
        package["asset_attempt_id"] = uuid.uuid4().hex


def _required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is required")
    return value


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _claim_asset_job(job_id: str) -> dict[str, Any] | None:
    encoded = urllib.parse.quote(job_id, safe="")
    rows = _supabase_request(
        "GET",
        f"content_jobs?id=eq.{encoded}&status=eq.ASSET_QUEUED"
        "&content_package->>byop_principal=is.null"
        "&select=id,idea_flow_id,idea,visual_prompt,retry_count,content_package"
        "&limit=1",
    ) or []
    if not rows:
        return None

    row = dict(rows[0])
    package = dict(row.get("content_package") or {})
    package.update(
        {
            "asset_status": "GENERATING",
            "asset_worker_version": ASSET_WORKER_VERSION,
        }
    )
    if not requires_ceo_asset_review(package) and not is_commercial_product_job(package):
        # A fresh token on every claim prevents package/status ABA on recovery.
        package["asset_attempt_id"] = uuid.uuid4().hex
    updated = _supabase_request(
        "PATCH",
        f"content_jobs?id=eq.{encoded}&status=eq.ASSET_QUEUED"
        f"&content_package=eq.{_package_filter(dict(row.get('content_package') or {}))}",
        body={
            "status": "ASSET_GENERATING",
            "content_package": package,
            "error_message": None,
            "updated_at": _now(),
        },
        prefer="return=representation",
    ) or []
    return dict(updated[0]) if updated else None


def _claim_assets(limit: int = 2) -> list[dict[str, Any]]:
    rows = _supabase_request(
        "GET",
        "content_jobs?status=eq.ASSET_QUEUED"
        "&content_package->>byop_principal=is.null"
        "&select=id"
        f"&order=updated_at.asc&limit={limit}",
    ) or []

    claimed: list[dict[str, Any]] = []
    for row in rows:
        job = _claim_asset_job(str(row["id"]))
        if job is not None:
            claimed.append(job)
    return claimed


def _upload_asset(data: bytes, object_path: str, *, content_type: str = "image/png", upsert: bool = True) -> None:
    if any(segment in object_path for segment in ("/original/", "/derivative/")) and upsert:
        raise OriginalPersistenceError("Immutable asset objects cannot be overwritten")
    base_url = _required_env("SUPABASE_URL").rstrip("/")
    secret_key = _required_env("SUPABASE_SECRET_KEY")
    encoded_path = urllib.parse.quote(object_path, safe="/")
    request = urllib.request.Request(
        f"{base_url}/storage/v1/object/{ASSET_BUCKET}/{encoded_path}",
        data=data,
        headers={
            "apikey": secret_key,
            "Authorization": f"Bearer {secret_key}",
            "Content-Type": content_type,
            "x-upsert": "true" if upsert else "false",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            response.read()
    except urllib.error.HTTPError as exc:
        if not upsert and exc.code in {400, 409}:
            # Storage duplicate responses vary by version. Never overwrite;
            # accept only an existing object whose full bytes match exactly.
            if _download_original(object_path, media_type=content_type) == data:
                return
        raise RuntimeError("Asset upload failed") from exc
    except Exception as exc:
        raise RuntimeError("Asset upload failed") from exc


def _video_asset_is_publishable(provider_meta: dict[str, object]) -> bool:
    mode = str(provider_meta.get("mode") or "").strip().lower()
    provider = str(provider_meta.get("provider") or "").strip().lower()
    return (
        (mode == "ai_generated" and provider != "local_template")
        or (mode == "product_grounded" and provider == "product_source")
    )


def _finish_asset(job: dict[str, Any], object_path: str, provider_meta: dict[str, object]) -> None:
    job_id = urllib.parse.quote(str(job["id"]), safe="")
    package = dict(job.get("content_package") or {})
    original = package.get("original_asset")
    if original is not None:
        _validated_attempt(job)
        if not isinstance(original, dict) or original.get("state") != "STORED" or original.get("source_job_id") != str(job["id"]):
            raise OriginalPersistenceError("Original is incomplete before derivative attachment")
        digest = provider_meta.get("asset_sha256")
        if (not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
                or object_path != f"{job['id']}/derivative/{digest}.png"):
            raise OriginalPersistenceError("Derivative reference is not job/digest bound")
        package["asset_source_sha256"] = original["sha256"]
        package["asset_sha256"] = provider_meta["asset_sha256"]
    route = str(package.get("pipeline_route") or "VISUAL")
    package.update(
        {
            "asset_status": "READY",
            "asset_storage_path": object_path,
            "asset_generated_at": _now(),
            "asset_count": 1,
            "asset_layout": "cover_v1",
            "asset_worker_version": ASSET_WORKER_VERSION,
            "asset_provider": provider_meta.get("provider"),
            "asset_mode": provider_meta.get("mode") or "cover_v1",
            "asset_provider_version": provider_meta.get("provider_version"),
            "asset_provider_attempts": provider_meta.get("attempts") or [],
            "brand_applied": provider_meta.get("brand_applied") is True,
            "brand_text": provider_meta.get("brand_text"),
            "brand_stamp_version": provider_meta.get("brand_stamp_version"),
            "brand_position": provider_meta.get("brand_position"),
        }
    )
    if str(provider_meta.get("mode") or "").strip().lower() == "product_grounded":
        package["product_grounding_status"] = "VERIFIED"
        package["product_grounding_source_url"] = provider_meta.get("source_url")
        package["product_grounding_source_sha256"] = provider_meta.get("source_sha256")

    if "asset_forge_manifest" in provider_meta:
        package["asset_forge_manifest"] = provider_meta["asset_forge_manifest"]
    if requires_ceo_asset_review(package):
        package["asset_review_status"] = "PENDING"
        package["asset_sha256"] = provider_meta.get("asset_sha256")
        package.pop("asset_review_sha256", None)

    if route == "VIDEO" and not _video_asset_is_publishable(provider_meta):
        package["asset_status"] = "FAILED"
        package["asset_quality_gate"] = {
            "result": "FAIL",
            "reason": (
                "VIDEO jobs require a real generated visual. "
                "Local text-template fallback is not publishable."
            ),
        }
        _persist_claimed(job, {
                "status": "ASSET_FAILED",
                "content_package": package,
                "qa_status": "FAIL",
                "error_message": (
                    "Video visual generation fell back to local_template; "
                    "final render was blocked to prevent a text-card video."
                ),
                "updated_at": _now(),
            })
        return

    next_status = "ASSET_READY" if route == "VIDEO" else "READY_TO_PUBLISH"
    if requires_ceo_asset_review(package):
        next_status = "READY_FOR_REVIEW"
    body = {
            "status": next_status,
            "content_package": package,
            "qa_status": "PENDING" if requires_ceo_asset_review(package) else "PASS",
            "error_message": None,
            "updated_at": _now(),
        }
    if original is not None:
        _persist_claimed(job, body)
    else:
        _supabase_request("PATCH", f"content_jobs?id=eq.{job_id}&status=eq.ASSET_GENERATING", body=body)


def _fail_asset(job: dict[str, Any], exc: Exception) -> None:
    job_id = urllib.parse.quote(str(job["id"]), safe="")
    retry_count = int(job.get("retry_count") or 0) + 1
    retry = (
        retry_count <= 2
        and not isinstance(exc, (ProductGroundingError, CharacterAssetError, OriginalPersistenceError))
        and "original_asset" not in (job.get("content_package") or {})
        and "asset_forge_request" not in (job.get("content_package") or {})
    )
    package = dict(job.get("content_package") or {})
    package["asset_status"] = "PENDING" if retry else "FAILED"
    if isinstance(exc, ProductGroundingError):
        package["product_grounding_status"] = "BLOCKED"
        package["product_grounding_error"] = str(exc)
    body = {
            "status": "ASSET_QUEUED" if retry else "ASSET_FAILED",
            "content_package": package,
            "retry_count": retry_count,
            "error_message": f"{type(exc).__name__}: {str(exc)[:500]}",
            "updated_at": _now(),
        }
    if isinstance(exc, OriginalPersistenceError) or "original_asset" in package or "asset_attempt_id" in package:
        try:
            _persist_claimed(job, body)
        except OriginalPersistenceError:
            # Lost acknowledgement or stale claim: never overwrite/requeue a
            # newer attempt merely to report this attempt's failure.
            return
    else:
        _supabase_request("PATCH", f"content_jobs?id=eq.{job_id}", body=body)


def _process_claimed_asset(job: dict[str, Any]) -> bool:
    if (job.get("content_package") or {}).get("byop_principal"):
        return False  # BYOP requires its authenticated atomic execution claim.
    try:
        package = dict(job.get("content_package") or {})
        character_requested = requires_ceo_asset_review(package)
        if package.get("original_asset") is not None and (
            character_requested or is_commercial_product_job(package)
        ):
            raise OriginalPersistenceError("Original source type changed; explicit regeneration required")
        if character_requested and (
            not isinstance(package.get("asset_forge_request"), dict)
            or is_commercial_product_job(package)
        ):
            raise CharacterAssetError("CEO request is invalid or conflicts with product grounding")
        if is_commercial_product_job(package):
            grounding = validate_product_grounding(package)
            data, provider_meta = download_grounded_product_image(
                str(grounding["image_urls"][0])
            )
            package["product_grounding"] = grounding
            job["content_package"] = package
            provider_meta["product_identity_status"] = grounding["identity_status"]
            provider_meta["product_title"] = grounding["canonical_title"]
        else:
            prompt = str(job.get("visual_prompt") or "").strip()
            if not prompt:
                prompt = (
                    "Editorial social media visual, clean premium creator-tech design, "
                    f"topic: {str(job.get('idea') or '')[:400]}"
                )
            character_options = (
                {"asset_forge_request": package["asset_forge_request"]}
                if character_requested else {}
            )
            def generate():
                return generate_asset(
                    prompt,
                    fallback_title=str(job.get("idea") or "SoloForge")[:240],
                    fallback_subtitle=str(package.get("goal") or "").strip() or None,
                    **character_options,
                )
            # CEO adapters return a processed image, not raw provider bytes.
            # BYOP and product-grounded flows keep their existing contracts.
            data, provider_meta = generate() if character_requested else _preserved_source(job, generate)
        data, brand_meta = stamp_image_bytes(data)
        provider_meta = {**provider_meta, **brand_meta}
        provider_meta["asset_sha256"] = hashlib.sha256(data).hexdigest()
        if (job.get("content_package") or {}).get("original_asset") is not None:
            _assert_active_attempt(job)
            object_path = f"{job['id']}/derivative/{provider_meta['asset_sha256']}.png"
            _upload_asset(data, object_path, upsert=False)
        else:
            object_path = (
                f"{job['id']}/{provider_meta['asset_sha256']}.png"
                if character_requested else f"{job['id']}/cover.png"
            )
            _upload_asset(data, object_path)
        _finish_asset(job, object_path, provider_meta)
        return True
    except Exception as exc:
        print(
            "content_asset_error",
            {
                "idea_flow_id": job.get("idea_flow_id"),
                "exception_type": type(exc).__name__,
            },
        )
        _fail_asset(job, exc)
        return False


def process_asset_job(job_id: str) -> bool:
    if not generation_execution_authorized():
        return False
    job = _claim_asset_job(job_id)
    return _process_claimed_asset(job) if job is not None else False


def process_assets_once() -> int:
    if not generation_execution_authorized():
        return 0
    return sum(1 for job in _claim_assets() if _process_claimed_asset(job))


async def content_asset_worker_loop() -> None:
    await asyncio.sleep(6)
    while True:
        try:
            await asyncio.to_thread(process_assets_once)
        except Exception as exc:
            print(
                "content_asset_worker_loop_error",
                {"exception_type": type(exc).__name__},
            )
        await asyncio.sleep(30)
