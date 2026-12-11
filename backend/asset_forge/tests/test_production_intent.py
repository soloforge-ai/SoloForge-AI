"""Owner V2, immutable media and FFmpeg run locally; persistence is isolated."""
import base64
from io import BytesIO

from PIL import Image
import pytest

from test_product_promo import OTHER, TOKEN, path, picture, setup  # noqa: F401
from backend import content_jobs_api, product_promo as promo, production_intent
from backend.product_review_image import _font, _supported_copy, _wrap


BASE = "/v1/content-jobs"
INTENT = BASE + "/intent"


@pytest.fixture
def client_and_rows(setup, monkeypatch):
    monkeypatch.setenv("SOLOFORGE_INTENT_PRODUCTION_ENABLED", "true")
    return setup[0], setup[1]


def product():
    image = base64.b64encode(picture()).decode("ascii")
    return {
        "text": "ขวดตัวอย่าง ราคา 499 บาท",
        "kind": "product",
        "title": "ขวดตัวอย่าง",
        "facts": [{"text": "ความจุ 500 มล.", "evidence": "Owner-checked label"}],
        "links": ["https://example.test/product"],
        "attachments": [
            {"role": "product_image", "data_base64": image, "price_free": True},
            {"role": "screenshot", "data_base64": image},
        ],
    }


def test_product_recommendations_report_fit_separately_from_producibility(client_and_rows):
    client, rows = client_and_rows
    source = product()
    source["attachments"] = []
    response = client.post(INTENT + "/analyze", json=source)
    assert response.status_code == 200
    analysis = response.json()
    assert analysis["mode"] == "SUGGEST"
    assert {item["id"] for item in analysis["options"]} == {"review_image", "affiliate_clip"}
    assert all(item["reason"] and item["availability"] == "BLOCKED"
               and "PRODUCT_IMAGE_REQUIRED" in item["reasons"] for item in analysis["options"])
    raw = client.post(INTENT + "/analyze", json={"text": "สินค้าแก้วเก็บความเย็น 500 มล."}).json()
    assert {item["id"] for item in raw["options"]} == {"review_image", "affiliate_clip"}
    supplied = client.post(INTENT + "/analyze", json=product()).json()
    assert all(item["availability"] == "SUPPORTED" for item in supplied["options"])
    invalid = product()
    invalid["facts"][0]["text"] = "ความจุ 500 มล.\nไม่ควรใช้เป็นข้อความบนภาพ"
    options = client.post(INTENT + "/analyze", json=invalid).json()["options"]
    assert next(item for item in options if item["id"] == "affiliate_clip")["reasons"] == [
        "INVALID_PRODUCTION_INPUT"
    ]
    assert not rows


def test_direct_price_free_image_overrides_video_prediction_and_exports_one_png(client_and_rows, monkeypatch):
    monkeypatch.setattr(content_jobs_api, "_require_session", lambda _: None)
    client, rows = client_and_rows
    source = product()
    command = {"output": "review_image", "quantity": 1, "no_price": True}
    body = {**source, "command": command, "selection": "affiliate_clip"}
    analyzed = client.post(INTENT + "/analyze", json=body).json()
    assert analyzed["mode"] == "DIRECT" and "options" not in analyzed
    result = client.post(INTENT + "/produce", json=body)
    assert result.status_code == 200, result.text
    job = result.json()
    assert job["output"] == "review_image" and job["state"] == "EXPORT_AVAILABLE"
    package = rows[job["job_id"]]["content_package"]
    saved = package["production_intent"]
    assert "local_promo" not in package and saved["command"] | command == saved["command"]
    assert saved["source"]["text"] == source["text"] and saved["source"]["links"] == source["links"]
    assert [f["role"] for f in saved["source"]["attachments"]] == ["product_image", "screenshot"]
    assert all(f["object"] == f["sha256"] + ".source" for f in saved["source"]["attachments"])
    assert client.post(INTENT + "/produce", json=body).json() == job
    assert len(rows) == 1
    image = client.get(f"{BASE}/{job['job_id']}/intent/image")
    assert image.status_code == 200
    assert image.headers["x-content-sha256"] == job["artifact_sha256"] == promo.sha(image.content)
    with Image.open(BytesIO(image.content)) as media:
        assert media.format == "PNG" and media.size == (1080, 1080)
        assert media.n_frames == 1
        assert media.getpixel((540, 540)) == (37, 116, 200)
    assert client.get(f"{BASE}/{job['job_id']}").status_code == 404
    assert client.get(f"{BASE}/{job['job_id']}/local-promo").status_code == 404
    assert client.get(INTENT + "/jobs").json()["items"] == [job]


def test_affiliate_selection_auto_renders_and_keeps_hash_bound_reviews(client_and_rows):
    client, rows = client_and_rows
    source = product()
    production = client.post(INTENT + "/produce", json={**source, "selection": "affiliate_clip"})
    assert production.status_code == 200, production.text
    job = rows[production.json()["job_id"]]
    assert production.json()["state"] == "REVIEW_REQUIRED"
    package = job["content_package"]
    storyboard = package["local_promo"]
    assert package["production_intent"]["source"]["facts"] == source["facts"]
    assert storyboard["brief"]["claims"] == [source["facts"][0]["text"]]
    assert client.post(path(job, "/render")).status_code == 409
    assert client.put(path(job), json={
        "expected_revision": 1, "canonical_title": "wrong", "hook": "wrong", "cta": "wrong",
        "claims": ["wrong"], "facts": [{"text": "wrong", "evidence": "wrong"}],
        "image_base64": source["attachments"][0]["data_base64"],
    }).status_code == 409
    decision = {"revision": 1, "sha256": storyboard["snapshot_sha256"], "approved": True}
    persisted = package["production_intent"]["source"]
    persisted["text"] = "changed while reviewing"
    assert client.post(path(job, "/storyboard-review"), json=decision).status_code == 409
    persisted["text"] = source["text"]
    rendered = client.post(path(job, "/storyboard-review"), json=decision)
    assert rendered.status_code == 200, rendered.text
    finished = rendered.json()["content_package"]
    output = finished["local_promo"]
    assert finished["production_intent"]["source"]["text"] == source["text"]
    assert output["state"] == "READY" and output["qa"]["output_sha256"] == output["output_sha256"]
    assert client.get(path(job, "/video?export=true")).status_code == 409
    assert client.post(path(job, "/review"), json={
        **decision, "sha256": output["output_sha256"],
    }).status_code == 200
    replay = client.post(path(job, "/storyboard-review"), json=decision)
    assert replay.status_code == 200
    assert replay.json()["content_package"]["local_promo"]["final_review"]["approved"] is True
    rendered_bytes = client.get(path(job, "/video?export=true"))
    assert rendered_bytes.status_code == 200 and rendered_bytes.content[4:8] == b"ftyp"
    assert promo.sha(rendered_bytes.content) == output["output_sha256"]


def test_quote_preserves_original_reference_and_unknown_spoiler_without_offering_fake_output(client_and_rows):
    client, rows = client_and_rows
    source = {"text": "  “คืนที่ไร้ดาว”\nบรรทัดสอง  ", "kind": "quote", "reference": "บทที่ 4"}
    result = client.post(INTENT + "/analyze", json=source).json()
    assert result["source"] == {"quote": source["text"], "reference": "บทที่ 4", "spoiler": "unknown"}
    assert {item["id"] for item in result["options"]} == {"quote_card", "quote_post"}
    assert all(item["availability"] == "BLOCKED" for item in result["options"])
    supplied = client.post(INTENT + "/analyze", json={**source, "spoiler": "contains_spoiler"}).json()
    assert supplied["source"] == {**result["source"], "spoiler": "contains_spoiler"}
    assert not rows


def test_unsupported_or_missing_inputs_fail_closed_before_persistence(client_and_rows):
    client, rows = client_and_rows
    command = {"output": "review_image", "requires_provider": True}
    blocked = client.post(INTENT + "/produce", json={**product(), "command": command}).json()
    assert blocked == {"state": "BLOCKED", "reasons": ["PROVIDER_EXECUTION_UNAVAILABLE"]}
    source = product()
    source["attachments"][0]["price_free"] = False
    blocked = client.post(INTENT + "/produce", json={**source,
        "command": {"output": "review_image", "no_price": True}, "selection": "affiliate_clip"}).json()
    assert blocked == {"state": "BLOCKED", "reasons": ["PRICE_FREE_IMAGE_REQUIRED"]}
    blocked = client.post(INTENT + "/produce", json={
        **source, "command": {"output": "affiliate_clip", "quantity": 2}}).json()
    assert blocked == {"state": "BLOCKED", "reasons": ["UNSUPPORTED_QUANTITY"]}
    assert not rows


def test_input_once_derives_verbatim_evidence_and_preserves_two_originals(client_and_rows):
    client, rows = client_and_rows
    source = product()
    raw = "ชื่อสินค้า: ขวดน้ำพกพา\nคุณสมบัติ: ฝาปิดซิลิโคน\nFact: ความจุ 500 มล.\nลิงก์แอฟฟิลิเอต: https://example.test/store"
    source.update(text=raw, links=[])
    source.pop("title")
    source.pop("facts")
    source["attachments"][0]["name"] = "front.png"
    source["attachments"][1].update(role="product_image", name="side.png", price_free=True)
    analysis = client.post(INTENT + "/analyze", json=source).json()
    assert {item["availability"] for item in analysis["options"]} == {"SUPPORTED"}
    assert analysis["product"]["affiliate_url"] == "https://example.test/store"
    assert analysis["product"]["title"] == "ขวดน้ำพกพา"
    assert analysis["product"]["facts"][0] == {
        "text": "ฝาปิดซิลิโคน", "evidence": "Owner source line 2: คุณสมบัติ: ฝาปิดซิลิโคน",
    }
    clip = client.post(INTENT + "/produce", json={**source, "selection": "affiliate_clip"}).json()
    package = rows[clip["job_id"]]["content_package"]
    assert package["local_promo"]["brief"]["claims"] == ["ฝาปิดซิลิโคน", "ความจุ 500 มล."]
    assert package["product_grounding"]["affiliate_url"] == "https://example.test/store"
    intent = package["production_intent"]
    assert intent["source"]["text"] == raw and intent["source"]["title"] is None
    assert [file["name"] for file in intent["source"]["attachments"]] == ["front.png", "side.png"]


def test_review_copy_omits_price_and_wraps_thai_at_word_boundaries():
    title, facts = _supported_copy("ราคา 499 บาท", [
        promo.Fact(text="ฝาปิดซิลิโคน", evidence="Owner label"),
        promo.Fact(text="THB 499", evidence="Owner label"),
        promo.Fact(text="ไม่ยืนยัน", evidence=" "),
    ], no_price=True)
    assert title == "สรุปข้อมูลสินค้า" and facts == ["ฝาปิดซิลิโคน"]
    sample = "ขวดน้ำพกพาพร้อมฝาปิดซิลิโคน"
    font = _font(32, "Regular")
    limit = font.getlength("ขวดน้ำพกพา") + 1
    lines = _wrap(sample, font, limit, 4)
    assert len(lines) > 1 and "".join(lines) == sample
    assert all(font.getlength(line) <= limit for line in lines)


def test_screenshot_text_is_previewed_without_becoming_unchecked_claims(client_and_rows, monkeypatch):
    client, rows = client_and_rows
    source = product()
    source.pop("title")
    source.pop("facts")
    detected = "ชื่อสินค้า: ขวดน้ำ\nคุณสมบัติ: ฝาปิดซิลิโคน"
    monkeypatch.setattr(production_intent, "transcribe_product_screenshot", lambda data: detected)
    result = client.post(INTENT + "/analyze", json=source).json()
    assert result["screenshot_text"]["text"] == detected
    assert result["product"]["facts"] == []
    blocked = client.post(INTENT + "/produce", json={**source, "selection": "affiliate_clip"}).json()
    assert blocked == {"state": "BLOCKED", "reasons": ["GROUNDED_TITLE_AND_FACT_REQUIRED"]}
    command = {"output": "affiliate_clip"}
    direct = client.post(INTENT + "/produce", json={**source, "command": command}).json()
    assert direct["state"] == "BLOCKED"
    assert direct["screenshot_text"]["text"] == detected
    assert not rows
    checked = detected.replace("ขวดน้ำ", "ขวดน้ำพกพา")
    reviewed = {**source, "text": source["text"] + "\n" + checked}
    job = client.post(INTENT + "/produce", json={**reviewed, "command": command}).json()
    assert job["state"] == "REVIEW_REQUIRED"
    saved = rows[job["job_id"]]["content_package"]["production_intent"]
    assert saved["mode"] == "DIRECT"
    assert saved["source"]["text"] == reviewed["text"]


def test_intent_gate_and_owner_identity(client_and_rows, setup, monkeypatch):
    client, rows = client_and_rows
    assert client.post(INTENT + "/analyze", json=product(), headers={"Authorization": "Bearer invalid"}).status_code == 401
    job = client.post(INTENT + "/produce", json={**product(), "command": {"output": "review_image"}}).json()
    setup[2]["owner_id"] = OTHER
    assert client.get(f"{BASE}/{job['job_id']}/intent/image").status_code == 404
    assert client.get(INTENT + "/jobs").json()["items"] == []
    monkeypatch.delenv("SOLOFORGE_INTENT_PRODUCTION_ENABLED")
    assert client.post(INTENT + "/produce", json=product(), headers={"Authorization": TOKEN}).status_code == 404
    assert len(rows) == 1
