"""Owner-scoped intake and deterministic production for an explicit deliverable."""

import os
from shutil import which
from typing import Literal
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter, field_validator

from . import product_promo as promo
from .product_grounding import extract_local_product_source
from .product_review_image import ReviewRendererUnavailable, render_product_review
from .product_source_ocr import transcribe_product_screenshot
from .content_intake import recommend_formats

MAX_ATTACHMENT = 4 * 1024 * 1024
OUTPUTS = {
    "review_image": "Product review image",
    "affiliate_clip": "15-second product clip",
}


class Attachment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["product_image", "screenshot"]
    name: str | None = Field(default=None, max_length=255)
    data_base64: str = Field(min_length=1, max_length=5_592_408)
    price_free: bool = False


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    output: str = Field(min_length=1, max_length=60)
    quantity: int = Field(default=1, ge=1, le=24)
    no_price: bool = False
    requires_provider: bool = False


class Intake(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(default="", max_length=4000)
    kind: Literal["general", "product", "quote"] = "general"
    title: str | None = Field(default=None, max_length=120)
    facts: list[promo.Fact] = Field(default_factory=list, max_length=12)
    links: list[str] = Field(default_factory=list, max_length=8)
    reference: str | None = Field(default=None, max_length=500)
    spoiler: Literal["unknown", "safe", "contains_spoiler"] = "unknown"
    attachments: list[Attachment] = Field(default_factory=list, max_length=4)
    command: Command | None = None
    selection: str | None = Field(default=None, max_length=60)

    @field_validator("links")
    @classmethod
    def keep_original_links(cls, links):
        for link in links:
            TypeAdapter(HttpUrl).validate_python(link)
        return links


def require_enabled():
    if os.getenv("SOLOFORGE_INTENT_PRODUCTION_ENABLED", "").strip().lower() != "true":
        raise HTTPException(404, "Intent-driven production unavailable")


def _video_brief(body, photo):
    return promo.PromoBrief(
        canonical_title=body.title, hook=body.title,
        cta="See product details", claims=[fact.text for fact in body.facts[:3]],
        facts=body.facts, image_base64=photo.data_base64,
    )


def _delivery_reasons(body, command):
    reasons = []
    if command.output not in OUTPUTS:
        return ["UNSUPPORTED_OUTPUT"]
    if command.quantity != 1:
        reasons.append("UNSUPPORTED_QUANTITY")
    if command.requires_provider:
        reasons.append("PROVIDER_EXECUTION_UNAVAILABLE")
    photo = next((item for item in body.attachments if item.role == "product_image"), None)
    if not photo:
        reasons.append("PRODUCT_IMAGE_REQUIRED")
    elif command.output == "review_image" and command.no_price and not photo.price_free:
        reasons.append("PRICE_FREE_IMAGE_REQUIRED")
    try:
        local = promo.configured_store() == "local"
        settings = ("SOLOFORGE_PROMO_LOCAL_ROOT",) if local else ("SUPABASE_URL", "SUPABASE_SECRET_KEY")
        if any(not os.getenv(setting, "").strip() for setting in settings):
            reasons.append("PRIVATE_STORAGE_UNAVAILABLE")
    except HTTPException:
        reasons.append("PRIVATE_STORAGE_UNAVAILABLE")
    if command.output == "affiliate_clip":
        if command.no_price:
            reasons.append("UNSUPPORTED_PRICE_CONSTRAINT")
        if not body.title or not body.title.strip() or not body.facts:
            reasons.append("GROUNDED_TITLE_AND_FACT_REQUIRED")
        elif photo:
            try:
                promo.validate_brief(_video_brief(body, photo))
            except HTTPException:
                reasons.append("INVALID_PRODUCTION_INPUT")
        try:
            promo.require_enabled()
        except HTTPException:
            reasons.append("PRODUCT_PROMO_UNAVAILABLE")
        if not which("ffmpeg") or not which("ffprobe"):
            reasons.append("RENDERER_UNAVAILABLE")
    return reasons


def _choice(body, output, title, reason):
    reasons = _delivery_reasons(body, Command(output=output))
    return {"id": output, "title": title, "reason": reason,
            "availability": "BLOCKED" if reasons else "SUPPORTED", "reasons": reasons}


def _grounded_intake(body):
    if body.kind == "quote":
        return body, None
    reviewed = extract_local_product_source(body.text)
    labels = reviewed["title"] or reviewed["facts"] or reviewed["affiliate_url"]
    has_product = (body.kind == "product" or labels or body.title or body.facts
                   or any(file.role == "product_image" for file in body.attachments))
    if not has_product:
        return body, None
    adapter = TypeAdapter(HttpUrl)
    links = list(body.links)
    for link in reviewed["links"]:
        try:
            adapter.validate_python(link)
        except ValueError:
            continue
        if link not in links and len(links) < 8:
            links.append(link)
    title = body.title or reviewed["title"]
    facts = body.facts or [promo.Fact(**fact) for fact in reviewed["facts"]]
    product = {"title": title, "facts": [fact.model_dump() for fact in facts],
               "links": links, "affiliate_url": reviewed["affiliate_url"] if reviewed["affiliate_url"] in links else None}
    return body.model_copy(update={"title": title, "facts": facts, "links": links}), product


def suggestions(body, *, include_transcription=True):
    body, product = _grounded_intake(body)
    if body.command:
        reasons = _delivery_reasons(body, body.command)
        if not reasons and not _valid_attachments(body):
            reasons = ["INVALID_SOURCE_IMAGE"]
        return {"mode": "DIRECT", "command": body.command.model_dump(),
                "availability": "BLOCKED" if reasons else "SUPPORTED", "reasons": reasons}
    stripped = body.text.strip()
    if body.kind == "quote" or (stripped.startswith("“") and stripped.endswith("”")):
        options = [
            _choice(body, "quote_card", "Quote card", "Keep the excerpt verbatim and visibly attributed."),
            _choice(body, "quote_post", "Quote-led post", "Introduce the excerpt without adding invented source text."),
        ]
        source = {"quote": body.text, "reference": body.reference, "spoiler": body.spoiler}
    else:
        ranked = recommend_formats(body.text)
        product_context = (body.kind == "product" or body.title or body.facts
                           or stripped.startswith("สินค้า")
                           or ranked["recommended_format"] == "promo_post"
                           or any(item.role == "product_image" for item in body.attachments))
        if product_context:
            options = [
                _choice(body, "review_image", OUTPUTS["review_image"], "Show the original product clearly in one still."),
                _choice(body, "affiliate_clip", OUTPUTS["affiliate_clip"], "Present supported claims in a short clip."),
            ]
        else:
            options = [_choice(body, option["id"], option["title"], option["reason"])
                       for option in ranked["options"]]
        source = {"text": body.text}
    if any(option["availability"] == "SUPPORTED" for option in options) and not _valid_attachments(body):
        for option in options:
            if option["availability"] == "SUPPORTED":
                option.update(availability="BLOCKED", reasons=["INVALID_SOURCE_IMAGE"])
    response = {"mode": "SUGGEST", "source": source, "options": options,
                **({"product": product} if product else {})}
    if include_transcription and product and (not body.title or not body.facts):
        response.update(_screenshot_preview(body))
    return response


def _screenshot_preview(body):
    screenshot = next((file for file in body.attachments if file.role == "screenshot"), None)
    if screenshot is None:
        return {}
    try:
        data = promo.decode(screenshot.data_base64, MAX_ATTACHMENT)
        promo.validate_still(data)
        detected = transcribe_product_screenshot(data)
    except (HTTPException, OSError):
        detected = ""
    if detected and detected in body.text:
        return {}
    return {"screenshot_text": {"name": screenshot.name, "text": detected}}


def _attachment_bytes(body):
    attachments = [promo.decode(file.data_base64, MAX_ATTACHMENT) for file in body.attachments]
    for data in attachments:
        promo.validate_still(data)
    return attachments


def _valid_attachments(body):
    try:
        _attachment_bytes(body)
    except HTTPException:
        return False
    return True


def _store(mode, owner_id, job_id, data):
    if mode == "supabase":
        return promo._store_shared(owner_id, job_id, data, ".source")
    return promo.store(promo.media_dir(owner_id, job_id), data, ".source")


def _summary(job):
    package = job["content_package"]
    intent = package["production_intent"]
    video = package.get("local_promo")
    state = "EXPORT_AVAILABLE"
    if video and not (video.get("final_review") or {}).get("approved"):
        state = {"FAILED": "RENDER_FAILED", "RENDERING": "RENDERING"}.get(video["state"], "REVIEW_REQUIRED")
    return {"job_id": job["id"], "title": job["idea"], "output": intent["command"]["output"], "state": state,
            "artifact_sha256": intent.get("artifact_sha256")}


def list_jobs(request, owner_id):
    rows = request("GET", "content_jobs?select=id,idea,content_package"
                   f"&content_package->>local_owner_id=eq.{owner_id}"
                   "&content_package->>production_intent=not.is.null&order=created_at.desc&limit=50") or []
    return {"items": [_summary(row) for row in rows if row["content_package"].get("production_intent")
                      and row["content_package"].get("local_owner_id") == owner_id]}


def produce(request, patch, authorization, owner_id, body):
    original = body
    body, product = _grounded_intake(body)
    command = body.command
    if command is None:
        options = suggestions(body, include_transcription=False)["options"]
        if not any(choice["id"] == body.selection for choice in options):
            return {"state": "BLOCKED", "reasons": ["SELECT_RECOMMENDATION"]}
        command = Command(output=body.selection)
    reasons = _delivery_reasons(body, command)
    if reasons:
        response = {"state": "BLOCKED", "reasons": reasons}
        if body.command and "GROUNDED_TITLE_AND_FACT_REQUIRED" in reasons:
            response.update(_screenshot_preview(body))
        return response

    mode = promo.configured_store()
    try:
        attachments = _attachment_bytes(body)
    except HTTPException:
        return {"state": "BLOCKED", "reasons": ["INVALID_SOURCE_IMAGE"]}
    photo_index = next(i for i, file in enumerate(body.attachments) if file.role == "product_image")
    source = original.model_dump(mode="json", exclude={"command", "selection", "attachments"})
    source["attachments"] = [
        {"role": file.role, "name": file.name, "price_free": file.price_free, "sha256": promo.sha(data)}
        for file, data in zip(body.attachments, attachments, strict=True)
    ]
    context = {"source": source, "mode": "DIRECT" if body.command else "SUGGEST",
               "command": command.model_dump(), "media_store": mode}
    if product and (body != original or product["affiliate_url"]):
        context["grounded_product"] = product
    snapshot = promo.digest(context)
    job_id = str(uuid5(NAMESPACE_URL, f"soloforge-intent-v1/{owner_id}/{snapshot}"))

    def existing():
        rows = request("GET", f"content_jobs?id=eq.{job_id}&select=*&limit=1") or []
        if not rows:
            return None
        package = rows[0]["content_package"]
        if (package.get("local_owner_id") != owner_id
                or package.get("production_intent", {}).get("snapshot_sha256") != snapshot):
            raise HTTPException(409, "Production input changed")
        return _summary(rows[0])

    try:
        existing_job = existing()
    except RuntimeError:
        return {"state": "BLOCKED", "reasons": ["PRIVATE_STORAGE_UNAVAILABLE"]}
    if existing_job:
        return existing_job
    context["snapshot_sha256"] = snapshot
    try:
        if command.output == "affiliate_clip":
            brief = _video_brief(body, body.attachments[photo_index])
        else:
            png = render_product_review(attachments[photo_index], title=body.title,
                                        facts=body.facts, no_price=command.no_price)

        for ref, data in zip(source["attachments"], attachments, strict=True):
            ref["object"] = _store(mode, owner_id, job_id, data)
        if command.output == "affiliate_clip":
            job = promo.prepare(request, patch, authorization, brief, new_job_id=job_id,
                                production_intent=context)
        else:
            context["artifact"] = _store(mode, owner_id, job_id, png)
            context["artifact_sha256"] = promo.sha(png)
            if promo.owner(authorization) != owner_id:
                raise HTTPException(403, "Owner changed")
            rows = request("POST", "content_jobs", body={
                "id": job_id, "idea": body.title or "Product review image", "source": "production_intent",
                "status": "BACKLOG", "content_package": {"local_owner_id": owner_id,
                    "export_only": True, "production_intent": context},
            }, prefer="return=representation") or []
            if not rows:
                raise HTTPException(503, "Content Job persistence failed")
            job = rows[0]
        return _summary(job)
    except ReviewRendererUnavailable:
        return {"state": "BLOCKED", "reasons": ["RENDERER_UNAVAILABLE"]}
    except (RuntimeError, OSError):
        # A duplicate or ambiguous insert can be reconciled by its immutable input ID.
        try:
            return existing() or {"state": "BLOCKED", "reasons": ["PRIVATE_STORAGE_UNAVAILABLE"]}
        except RuntimeError:
            return {"state": "BLOCKED", "reasons": ["PRIVATE_STORAGE_UNAVAILABLE"]}
    except HTTPException as exc:
        if exc.status_code not in {422, 503}:
            raise
        return {"state": "BLOCKED", "reasons": [
            "INVALID_PRODUCTION_INPUT" if exc.status_code == 422 else "PRIVATE_STORAGE_UNAVAILABLE"
        ]}


def image_artifact(request, authorization, job_id):
    job = promo.get_job(request, authorization, job_id, intent_image=True)
    package = job["content_package"]
    intent = package.get("production_intent", {})
    if intent.get("command", {}).get("output") != "review_image" or not intent.get("artifact_sha256"):
        raise HTTPException(404, "Image unavailable")
    data = promo._read_media(promo.media_store(intent), package["local_owner_id"],
                            job["id"], intent["artifact"], ".source")
    if promo.sha(data) != intent["artifact_sha256"]:
        raise HTTPException(409, "Reviewed image bytes changed")
    return data, intent["artifact_sha256"]
