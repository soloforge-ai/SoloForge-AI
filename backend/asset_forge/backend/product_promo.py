"""Local product-profile operations for existing Content Jobs.

No provider transport. Database CAS is the claim boundary; media are private local
files, never public static assets. Deployment/storage migration is out of scope.
"""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from time import time
from uuid import UUID, uuid4
import base64
import hashlib
import json
import os
import re
import tempfile

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from PIL import Image

from .owner_v2 import OwnerV2, Unauthorized, Unavailable
from .product_grounding import validate_local_product, ProductGroundingError
from .content_job_skill_adapter import product_promo_storyboard
from .local_video import render_local_video

# FFmpeg/ffprobe subprocess timeouts total at most 450 seconds for Product Promo.
# Leave additional time for local I/O and committing the result before retry.
RENDER_CLAIM_SECONDS = 600


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=180)
    evidence: str = Field(min_length=1, max_length=500)


class PromoBrief(BaseModel):
    model_config = ConfigDict(extra="forbid")
    canonical_title: str = Field(min_length=1, max_length=120)
    hook: str = Field(min_length=1, max_length=120)
    claims: list[str] = Field(min_length=1, max_length=3)
    facts: list[Fact] = Field(min_length=1, max_length=12)
    cta: str = Field(min_length=1, max_length=120)
    image_base64: str = Field(min_length=1, max_length=28_000_000)
    audio_base64: str | None = Field(default=None, max_length=44_000_000)
    expected_revision: int = Field(default=0, ge=0)


class PromoDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    approved: bool


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def digest(value: dict) -> str:
    return sha(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode())


def require_enabled():
    """Product Promo is opt-in; absence of an explicit enablement is disabled."""
    if os.getenv("SOLOFORGE_PRODUCT_PROMO_ENABLED", "").strip().lower() != "true":
        raise HTTPException(404, "Product Promo unavailable")


def owner(authorization):
    try:
        return OwnerV2().authenticate(authorization)["owner_id"]
    except Unauthorized:
        raise HTTPException(401, "Valid Owner V2 session required") from None
    except Unavailable:
        raise HTTPException(503, "Owner V2 unavailable") from None


def media_dir(owner_id, job_id):
    root = os.getenv("SOLOFORGE_PROMO_LOCAL_ROOT")
    if not root:
        raise HTTPException(503, "Local promo media directory is not configured")
    path = Path(root).resolve() / str(UUID(owner_id)) / str(UUID(job_id))
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def decode(value, maximum):
    try:
        data = base64.b64decode(value, validate=True)
    except Exception:
        raise HTTPException(422, "Invalid media encoding") from None
    if not data or len(data) > maximum:
        raise HTTPException(422, "Media size limit exceeded")
    return data


def store(root, data, suffix):
    path = root / (sha(data) + suffix)
    # Write fully before atomic publication. Concurrent identical uploads are harmless.
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        staged = Path(tmp) / "asset"
        staged.write_bytes(data)
        try:
            os.link(staged, path)
        except FileExistsError:
            if path.read_bytes() != data:
                raise HTTPException(409, "Immutable media conflict")
    return path.name


def get_job(request, authorization, job_id):
    principal = owner(authorization)
    try:
        job_id = str(UUID(job_id))
    except ValueError:
        raise HTTPException(404, "Content Job unavailable") from None
    rows = request("GET", f"content_jobs?id=eq.{job_id}&select=*&limit=1") or []
    if not rows or rows[0].get("content_package", {}).get("local_owner_id") != principal:
        raise HTTPException(404, "Content Job unavailable")
    return rows[0]


def update(patch, authorization, job, promo, *, grounding=None, **fields):
    if owner(authorization) != job["content_package"]["local_owner_id"]:
        raise HTTPException(403, "Owner changed")
    package = {**job["content_package"], "local_promo": promo}
    if grounding is not None:
        package["product_grounding"] = grounding
    return patch(job["id"], {"content_package": package, **fields}, expected=job)


def require_render_available(promo):
    if promo["state"] != "RENDERING":
        return
    if "render_claim" not in promo:
        # Legacy rows have no expiry. Replacing the package via CAS fences the
        # old claim, whose original package can no longer finalize any output.
        return
    claim = promo["render_claim"]
    if not isinstance(claim, dict) or type(claim.get("expires_at")) is not int:
        raise HTTPException(409, "Render claim could not be verified")
    remaining = claim["expires_at"] - int(time())
    if remaining > 0:
        raise HTTPException(
            409, "Render in progress; refresh or retry after the claim expires",
            headers={"Retry-After": str(remaining)},
        )


def prepare(request, patch, authorization, body, job_id=None):
    principal = owner(authorization)
    job = get_job(request, authorization, job_id) if job_id else None
    previous = job["content_package"]["local_promo"] if job else None
    if body.expected_revision != (previous["brief"]["revision"] if previous else 0):
        raise HTTPException(409, "Refresh the Content Job revision")
    if previous:
        require_render_available(previous)
    facts = [fact.model_dump() for fact in body.facts]
    try:
        grounding = validate_local_product(body.canonical_title, body.claims, facts)
        for text in [body.hook, body.cta, *body.claims]:
            if not text.strip() or any(c in text for c in "{}\\\n\r") or "-->" in text or any(ord(c)<32 for c in text):
                raise ValueError("Plain, single-line copy required")
    except (ValueError, ProductGroundingError) as exc:
        raise HTTPException(422, str(exc)) from None
    image = decode(body.image_base64, 20 * 1024 * 1024)
    try:
        with Image.open(BytesIO(image)) as im:
            if im.format not in {"PNG", "JPEG", "WEBP"} or not 256 <= im.width*im.height <= 24_000_000 or getattr(im, "n_frames", 1) != 1:
                raise ValueError()
            im.verify()
    except Exception:
        raise HTTPException(422, "Valid bounded still product image required") from None
    job_id = job["id"] if job else str(uuid4())
    root = media_dir(principal, job_id)
    original = store(root, image, ".source")
    audio = decode(body.audio_base64, 32*1024*1024) if body.audio_base64 else None
    audio_file = store(root, audio, ".audio") if audio else None
    brief = {"canonical_title": body.canonical_title, "hook": body.hook, "cta": body.cta,
             "claims": body.claims, "facts": facts, "source_facts": [f["text"] for f in facts],
             "source_sha256": sha(image), "audio_sha256": sha(audio) if audio else None,
             "revision": body.expected_revision+1}
    promo = {"brief": brief, "original": original, "audio": audio_file, "state": "DRAFT",
             "storyboard_approval": None, "final_review": None, "artifact": None}
    package = {"local_owner_id": principal, "product_grounding": grounding,
               "local_promo": promo, "pipeline_route": "VIDEO", "export_only": True}
    storyboard = product_promo_storyboard({"content_package": package})
    promo["storyboard"] = storyboard
    promo["snapshot_sha256"] = digest({"brief": brief, "storyboard": storyboard})
    if job:
        # New inputs invalidate every approval/artifact, while old immutable files remain.
        return update(patch, authorization, job, promo, grounding=grounding, status="BACKLOG", hook=body.hook,
                      cta=body.cta, video_storage_path=None, render_qa=None)
    if owner(authorization) != principal:
        raise HTTPException(403, "Owner changed")
    rows = request("POST", "content_jobs", body={"id": job_id, "idea": body.canonical_title,
        "source": "local_product_promo", "status": "BACKLOG", "hook": body.hook,
        "cta": body.cta, "content_package": package}, prefer="return=representation") or []
    if not rows:
        raise HTTPException(503, "Content Job persistence failed")
    return rows[0]


def decide(request, patch, authorization, job_id, body, final=False):
    job = get_job(request, authorization, job_id)
    promo = deepcopy(job["content_package"]["local_promo"])
    if body.revision != promo["brief"]["revision"] or promo["state"] == "RENDERING":
        raise HTTPException(409, "Review revision changed")
    if final:
        data, _ = artifact(request, authorization, job_id, export=False)
        expected = sha(data)
    else:
        expected = promo["snapshot_sha256"]
    if body.sha256 != expected:
        raise HTTPException(409, "Reviewed content hash changed")
    key = "final_review" if final else "storyboard_approval"
    promo[key] = {"approved": body.approved, "sha256": expected, "revision": body.revision}
    if not final:
        promo["final_review"] = None
    return update(patch, authorization, job, promo)


def render(request, patch, authorization, job_id):
    job = get_job(request, authorization, job_id)
    promo = deepcopy(job["content_package"]["local_promo"])
    if digest({"brief": promo["brief"], "storyboard": promo["storyboard"]}) != promo["snapshot_sha256"]:
        raise HTTPException(409, "Input snapshot changed")
    approval = promo.get("storyboard_approval") or {}
    if (not approval.get("approved") or approval.get("sha256") != promo["snapshot_sha256"]
            or approval.get("revision") != promo["brief"]["revision"]):
        raise HTTPException(409, "Approve current storyboard first")
    if promo["state"] == "READY":
        artifact(request, authorization, job_id, export=False)
        return job
    require_render_available(promo)
    attempt = str(uuid4())
    expires_at = int(time()) + RENDER_CLAIM_SECONDS
    promo.update(
        state="RENDERING", render_claim={"id": attempt, "expires_at": expires_at},
        artifact=None, final_review=None,
    )
    promo.pop("output_sha256", None)
    promo.pop("qa", None)
    claimed = update(patch, authorization, job, promo)
    try:
        root = media_dir(job["content_package"]["local_owner_id"], job_id)
        output = root / f"{attempt}.mp4"
        audio = root / promo["audio"] if promo.get("audio") else None
        expected_audio_hash = promo["brief"]["audio_sha256"]
        if bool(audio) != bool(expected_audio_hash):
            raise ValueError("Narration does not match approved brief")
        qa = render_local_video(root / promo["original"], audio, "", output,
                                profile="product_promo_v1", storyboard=promo["storyboard"],
                                expected_narration_sha256=expected_audio_hash)
        if int(time()) >= expires_at:
            raise HTTPException(409, "Render claim expired; retry explicitly")
        promo.pop("render_claim")
        promo.update(state="READY", artifact=output.name, output_sha256=qa["output_sha256"],
                     final_review=None, qa=qa)
        return update(patch, authorization, claimed, promo, status="READY_FOR_REVIEW", render_qa=qa)
    except Exception as exc:
        # No provider retry, no approved artifact overwrite, no partial export.
        promo.pop("render_claim", None)
        promo.pop("output_sha256", None)
        promo.pop("qa", None)
        promo.update(state="FAILED", artifact=None, final_review=None)
        try:
            update(patch, authorization, claimed, promo)
        except Exception:
            pass  # Another claim may own the row. An abandoned claim can expire.
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(422, "Local render failed; check image/audio and retry explicitly") from None


def _read_review_media(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        raise HTTPException(409, "Local media unavailable; save a new revision and render again") from None


def artifact(request, authorization, job_id, export):
    job = get_job(request, authorization, job_id)
    promo = job["content_package"]["local_promo"]
    if digest({"brief": promo["brief"], "storyboard": promo["storyboard"]}) != promo["snapshot_sha256"]:
        raise HTTPException(409, "Input snapshot changed")
    approval = promo.get("storyboard_approval") or {}
    if (promo["state"] != "READY" or not approval.get("approved")
            or approval.get("sha256") != promo["snapshot_sha256"]
            or approval.get("revision") != promo["brief"]["revision"]):
        raise HTTPException(409, "Current approved render unavailable")
    root = media_dir(job["content_package"]["local_owner_id"], job_id)
    expected_audio_hash = promo["brief"]["audio_sha256"]
    actual_audio_hash = sha(_read_review_media(root / promo["audio"])) if promo.get("audio") else None
    if actual_audio_hash != expected_audio_hash:
        raise HTTPException(409, "Narration changed")
    if sha(_read_review_media(root / promo["original"])) != promo["brief"]["source_sha256"]:
        raise HTTPException(409, "Product source changed")
    name = promo.get("artifact", "")
    if not isinstance(name, str) or not re.fullmatch(r"[0-9a-f-]{36}\.mp4", name):
        raise HTTPException(409, "Invalid artifact")
    data = _read_review_media(root / name)
    if sha(data) != promo.get("output_sha256"):
        raise HTTPException(409, "Rendered bytes changed")
    review = promo.get("final_review") or {}
    if export and (not review.get("approved") or review.get("sha256") != sha(data)
                   or review.get("revision") != promo["brief"]["revision"]):
        raise HTTPException(409, "Approve this exact video before exporting")
    if get_job(request, authorization, job_id)["content_package"] != job["content_package"]:
        raise HTTPException(409, "Content Job changed during media read")
    return data, sha(data)


def original(request, authorization, job_id):
    job = get_job(request, authorization, job_id)
    p = job["content_package"]["local_promo"]
    root = media_dir(job["content_package"]["local_owner_id"], job_id)
    data = _read_review_media(root / p["original"])
    if sha(data) != p["brief"]["source_sha256"]:
        raise HTTPException(409, "Product original changed")
    if get_job(request, authorization, job_id)["content_package"] != job["content_package"]:
        raise HTTPException(409, "Content Job changed during source read")
    return data, sha(data)
