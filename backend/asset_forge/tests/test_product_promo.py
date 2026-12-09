"""Offline Content Job vertical slice. Real Owner V2 validation and FFmpeg;
only session RPC, job persistence and approved local fixtures are faked.
"""
import base64
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
from io import BytesIO
import json
import math
import struct
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4
import wave

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pytest

from backend import content_jobs_api as api, product_promo as promo, local_video, owner_v2, private_storage, publishing_api

OWNER = '11111111-1111-4111-8111-111111111111'
OTHER = '22222222-2222-4222-8222-222222222222'
TOKEN = 'Bearer sf_owner_v2_' + 'a'*43


def picture():
    image = Image.new('RGB', (800, 600), 'white')
    draw = ImageDraw.Draw(image)
    draw.rectangle((2, 2, 797, 597), outline='red', width=12)
    draw.rounded_rectangle((240, 80, 560, 520), radius=25, fill='#2574c8')
    draw.rectangle((320, 20, 480, 90), fill='#222222')
    out = BytesIO(); image.save(out, format='PNG')
    return out.getvalue()


def brief():
    return {'canonical_title': 'ขวดน้ำตัวอย่าง', 'hook': 'ขวดน้ำสำหรับทุกวัน',
            'claims': ['ความจุ 500 มล.'], 'facts': [{'text': 'ความจุ 500 มล.', 'evidence': 'Owner-checked fixture label'}],
            'cta': 'ดูรายละเอียดสินค้า', 'image_base64': base64.b64encode(picture()).decode()}


@pytest.fixture
def setup(tmp_path, monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError('Network/provider/publishing forbidden')
    monkeypatch.setattr(socket.socket, 'connect', forbidden)
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    from backend import content_generation, asset_provider, audio_generation, publora_publishing
    for module, name in [(content_generation, '_call_provider'), (asset_provider, 'generate_asset'),
                         (publora_publishing, '_publora_request')]:
        monkeypatch.setattr(module, name, forbidden)
    monkeypatch.setattr(api, 'process_selected_job', forbidden)
    monkeypatch.setattr(api, 'process_video_asset_job', forbidden)
    monkeypatch.setenv('OWNER_V2_AUTH_ENABLED', 'true')
    monkeypatch.setenv('SOLOFORGE_PROMO_LOCAL_ROOT', str(tmp_path/'media'))
    monkeypatch.setenv('SOLOFORGE_PROMO_MEDIA_STORE', 'local')
    monkeypatch.setenv('SOLOFORGE_PRODUCT_PROMO_ENABLED', 'true')
    session = {'owner_id': OWNER, 'primary_email': 'owner@example.test', 'status': 'active'}
    def rpc(name, body):
        assert name == 'session_identity'
        return deepcopy(session) if body['p_session_hash'] == owner_v2.digest(TOKEN[7:]) and session['status']=='active' else None
    real_owner = owner_v2.OwnerV2(call=rpc)
    monkeypatch.setattr(promo, 'OwnerV2', lambda: real_owner)
    rows = {}; lock = threading.Lock()
    def request(method, path, body=None, **kwargs):
        with lock:
            query = parse_qs(urlsplit(path).query)
            if method == 'POST':
                rows[body['id']] = deepcopy(body)
                return [deepcopy(body)]
            if 'id' not in query:
                principal = query.get('content_package->>local_owner_id', ['eq.'])[0][3:]
                return [deepcopy(row) for row in rows.values() if row['content_package'].get('local_owner_id') == principal]
            job_id = query['id'][0][3:]
            job = rows.get(job_id)
            if not job: return []
            if method == 'GET': return [deepcopy(job)]
            assert method == 'PATCH'
            expected = json.loads(query['content_package'][0][3:])
            if job['content_package'] != expected or query['status'][0][3:] != job['status']:
                return []
            job.update(deepcopy(body))
            return [deepcopy(job)]
    monkeypatch.setattr(api, '_supabase_request', request)
    monkeypatch.setattr(publishing_api, '_supabase_request', request)
    app = FastAPI(); app.include_router(api.router)
    with TestClient(app) as client:
        client.headers['Authorization'] = TOKEN
        yield client, rows, session, tmp_path


def create(setup, payload=None):
    client = setup[0]
    response = client.post('/v1/content-jobs/local-promo', json=payload or brief())
    assert response.status_code == 200, response.text
    return response.json()


def path(job, action=''):
    return '/v1/content-jobs/'+job['id']+'/local-promo'+action


def approve_story(setup, job):
    p = job['content_package']['local_promo']
    r = setup[0].post(path(job, '/storyboard-review'), json={
        'revision': p['brief']['revision'], 'sha256': p['snapshot_sha256'], 'approved': True})
    assert r.status_code == 200, r.text
    return r.json()


def test_browser_can_read_verified_media_hash(setup, monkeypatch):
    from main import app as asset_forge_app

    job = approve_story(setup, create(setup))

    def render(source, audio, script, output, **kwargs):
        output.write_bytes(b"offline rendered media")
        return {"output_sha256": promo.sha(output.read_bytes())}

    monkeypatch.setattr(promo, "render_local_video", render)
    assert setup[0].post(path(job, "/render")).status_code == 200
    browser = TestClient(asset_forge_app, headers={
        "Origin": "https://offline-browser.example.test",
        "Authorization": TOKEN,
    })
    for suffix in ("/original", "/video"):
        response = browser.get(path(job, suffix))
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == "*"
        assert response.headers["access-control-expose-headers"].lower() == "x-content-sha256"
        assert response.headers["x-content-sha256"] == promo.sha(response.content)
    assert browser.get(path(job, "/video?export=true")).status_code == 409


@pytest.fixture
def shared_store(setup, monkeypatch):
    objects = {}
    calls = []
    public = set()
    failed = set()
    monkeypatch.setenv("SOLOFORGE_PROMO_MEDIA_STORE", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://storage.example.test")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "offline-storage-fixture")

    def open_request(request, *, timeout):
        assert request.get_header("Authorization") == "Bearer offline-storage-fixture"
        assert timeout == 30
        assert urlsplit(request.full_url).netloc == "storage.example.test"
        path = urlsplit(request.full_url).path.removeprefix("/storage/v1/")
        method = request.get_method()
        calls.append((method, path))
        if method == "GET" and path.startswith("bucket/"):
            bucket = path.removeprefix("bucket/")
            return BytesIO(json.dumps({"id": bucket, "public": bucket in public}).encode())
        if method == "GET" and path.startswith("object/authenticated/"):
            key = path.removeprefix("object/authenticated/")
            if key not in objects:
                raise HTTPError(request.full_url, 404, "Missing", {}, BytesIO())
            return BytesIO(objects[key])
        assert method == "POST" and path.startswith("object/")
        assert request.get_header("X-upsert") == "false"
        key = path.removeprefix("object/")
        if key.split("/")[0] in failed:
            raise HTTPError(request.full_url, 503, "Offline failure", {}, BytesIO())
        if key in objects:
            raise HTTPError(request.full_url, 409, "Duplicate", {}, BytesIO())
        objects[key] = request.data
        return BytesIO()

    monkeypatch.setattr(private_storage, "_open", open_request)
    return objects, calls, public, failed


def test_shared_media_recovers_and_exports_on_separate_instances(setup, shared_store, monkeypatch):
    client, rows, session, root = setup
    objects, calls, _, _ = shared_store
    now = 1000
    monkeypatch.setattr(promo, "time", lambda: now)
    audio = BytesIO()
    with wave.open(audio, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        wav.writeframes(b"\0\0" * 16000)

    local_roots = []
    scratch_roots = []

    def instance(name):
        local = root / name
        local_roots.append(local)
        monkeypatch.setenv("SOLOFORGE_PROMO_LOCAL_ROOT", str(local))
        scratch = root / f"{name}-scratch"
        scratch.mkdir()
        scratch_roots.append(scratch)
        monkeypatch.setattr(promo, "tempfile", SimpleNamespace(
            TemporaryDirectory=lambda **opts: tempfile.TemporaryDirectory(dir=scratch, **opts),
        ))

    instance("upload-instance")
    job = approve_story(setup, create(setup, {
        **brief(), "audio_base64": base64.b64encode(audio.getvalue()).decode(),
    }))
    persisted = rows[job["id"]]["content_package"]["local_promo"]
    assert persisted["media_store"] == "supabase"
    # Model process death after claiming the job, with only the row and objects surviving.
    persisted.update(state="RENDERING", render_claim={"id": str(uuid4()), "expires_at": now})
    assert {name.split("/")[0] for name in objects} == {"content-assets", "content-audio"}

    instance("render-instance")
    rendered = client.post(path(job, "/render"))
    assert rendered.status_code == 200, rendered.text
    state = rendered.json()["content_package"]["local_promo"]
    assert state["state"] == "READY"
    assert state["artifact"] == state["output_sha256"] + ".mp4"
    assert "render_claim" not in state
    assert all(f"/{OWNER}/{job['id']}/" in name for name in objects)
    assert all(not local.exists() for local in local_roots)
    assert all(not list(scratch.iterdir()) for scratch in scratch_roots)

    instance("review-instance")
    assert client.get(path(job, "/original")).content == picture()
    preview = client.get(path(job, "/video"))
    assert preview.status_code == 200
    assert client.get(path(job, "/video?export=true")).status_code == 409
    digest = promo.sha(preview.content)
    assert digest == preview.headers["X-Content-SHA256"]
    review = {"revision": 1, "sha256": digest, "approved": True}
    assert client.post(path(job, "/review"), json=review).status_code == 200
    assert client.get(path(job, "/video?export=true")).content == preview.content
    count = len(calls)
    session["owner_id"] = OTHER
    assert client.get(path(job, "/video?export=true")).status_code == 404
    assert len(calls) == count


def test_shared_media_fails_closed_for_public_bucket(setup, shared_store):
    client, rows, _, _ = setup
    objects, calls, public, _ = shared_store
    public.add("content-assets")
    assert client.post("/v1/content-jobs/local-promo", json=brief()).status_code == 503
    assert not objects and not rows
    assert calls == [("GET", "bucket/content-assets")]


def test_shared_upload_failure_does_not_attach_artifact_and_can_be_retried(setup, shared_store, monkeypatch):
    client, rows, _, _ = setup
    objects, _, _, failed = shared_store
    job = approve_story(setup, create(setup))

    def render(source, audio, script, output, **kwargs):
        output.write_bytes(b"offline rendered media")
        return {"output_sha256": promo.sha(output.read_bytes())}

    monkeypatch.setattr(promo, "render_local_video", render)
    failed.add("content-video")
    assert client.post(path(job, "/render")).status_code == 503
    state = rows[job["id"]]["content_package"]["local_promo"]
    assert state["state"] == "FAILED" and state["artifact"] is None
    assert client.get(path(job, "/video")).status_code == 409

    failed.clear()
    assert client.post(path(job, "/render")).status_code == 200
    assert client.get(path(job, "/video")).content == b"offline rendered media"
    key = next(name for name in objects if name.startswith("content-video/"))
    objects[key] = b"unexpected replacement"
    assert client.get(path(job, "/video")).status_code == 409


def test_shared_mode_keeps_legacy_reads_local_and_reuses_immutable_uploads(setup, shared_store, monkeypatch):
    client, _, _, _ = setup
    objects, calls, _, _ = shared_store
    monkeypatch.setenv("SOLOFORGE_PROMO_MEDIA_STORE", "local")
    legacy = create(setup)
    assert not objects and not calls
    monkeypatch.setenv("SOLOFORGE_PROMO_MEDIA_STORE", "supabase")
    assert client.get(path(legacy, "/original")).content == picture()
    assert not calls
    first = client.put(path(legacy), json={**brief(), "expected_revision": 1})
    assert first.status_code == 200
    second = client.put(path(legacy), json={**brief(), "expected_revision": 2})
    assert second.status_code == 200
    assert list(objects.values()) == [picture()]
    assert any(method == "GET" and path.startswith("object/authenticated/") for method, path in calls)

    count = len(calls)
    monkeypatch.setenv("SOLOFORGE_PROMO_MEDIA_STORE", "local")
    assert client.get(path(legacy, "/original")).status_code == 503
    assert len(calls) == count


def test_complete_silent_vertical_slice(setup):
    client, rows, session, root = setup
    job = create(setup)
    p = job['content_package']['local_promo']
    assert [(s['start'], s['end']) for s in p['storyboard']['scenes']] == [(0,3),(3,11),(11,15)]
    assert p['brief']['source_sha256'] == hashlib.sha256(picture()).hexdigest()
    assert client.get(path(job, '/original')).content == picture()
    assert len(client.get('/v1/content-jobs/local-promo/jobs').json()['items']) == 1
    assert client.post(path(job, '/render')).status_code == 409
    approve_story(setup, job)
    rendered = client.post(path(job, '/render'))
    assert rendered.status_code == 200, rendered.text
    job = rendered.json(); p = job['content_package']['local_promo']
    assert job['status'] == 'READY_FOR_REVIEW'
    assert p['qa']['provider_calls'] == p['qa']['publishing_calls'] == 0
    assert client.get(path(job, '/video?export=true')).status_code == 409
    preview = client.get(path(job, '/video')); assert preview.status_code == 200
    digest = hashlib.sha256(preview.content).hexdigest()
    assert digest == p['output_sha256'] == preview.headers['x-content-sha256']
    review = {'revision': 1, 'sha256': digest, 'approved': True}
    assert client.post(path(job, '/review'), json={**review, 'sha256':'0'*64}).status_code == 409
    assert client.post(path(job, '/review'), json=review).status_code == 200
    export = client.get(path(job, '/video?export=true')); assert export.content == preview.content
    proof = root/'reviewed-product-promo.mp4'; proof.write_bytes(export.content)
    video = local_video._probe_media(proof, 'video')
    assert (video['width'],video['height'],video['codec_name'],video['pix_fmt']) == (1080,1920,'h264','yuv420p')
    assert abs(video['duration_sec']-15) <= 1/30
    # Real sampled frames: full red product perimeter remains present; copy and brand are visible.
    frames = []
    for second in (1, 5, 12):
        frame = root/f'frame-{second}.png'
        subprocess.run(['ffmpeg','-nostdin','-v','error','-ss',str(second),'-i',str(proof),
                        '-frames:v','1','-threads','1',str(frame)],check=True,capture_output=True)
        im = Image.open(frame).convert('RGB'); frames.append(im.tobytes())
        red = [(x,y) for y in range(400,1500,4) for x in range(1080) if (lambda c:c[0]>150 and c[1]<100 and c[2]<100)(im.getpixel((x,y)))]
        assert red and min(x for x,y in red)>20 and max(x for x,y in red)<1060
        assert im.crop((650,1820,1070,1900)).convert('L').getextrema()[1] > 100
        assert im.crop((100,1500,980,1800)).convert('L').getextrema()[1] > 100
    assert frames[0] != frames[1] != frames[2]
    # Idempotent same-revision render preserves the approved artifact.
    assert client.post(path(job,'/render')).json()['content_package']['local_promo']['artifact'] == p['artifact']
    assert client.get(path(job,'/video?export=true')).content == export.content
    media = root/'media'/OWNER/job['id']
    assert (media/p['original']).read_bytes() == picture()
    assert client.post(path(job,'/review'),json={**review,'approved':False}).status_code == 200
    assert client.get(path(job,'/video?export=true')).status_code == 409
    # Changed claims produce a new revision; old media survive but cannot export.
    updated = client.put(path(job),json={**brief(),'expected_revision':1,'hook':'รายละเอียดขวดน้ำ'})
    assert updated.status_code == 200
    assert client.get(path(job,'/video?export=true')).status_code == 409
    assert (media/p['artifact']).read_bytes() == export.content


def test_owner_claims_and_revision_boundaries(setup):
    client, rows, session, _ = setup
    bad = brief(); bad['claims'] = ['invented claim']
    assert client.post('/v1/content-jobs/local-promo',json=bad).status_code == 422
    bad = brief(); bad['image_base64'] = base64.b64encode(b'corrupt').decode()
    assert client.post('/v1/content-jobs/local-promo',json=bad).status_code == 422
    job = create(setup)
    assert client.put(path(job),json=brief()).status_code == 409
    session['owner_id'] = OTHER
    assert client.get(path(job)).status_code == 404
    session['status'] = 'revoked'
    assert client.get(path(job)).status_code == 401
    session.update(owner_id=OWNER,status='active')
    assert client.get(path(job),headers={'Authorization':'Bearer invalid'}).status_code == 401
    # Legacy routes cannot operate on or publish a local promo row.
    from fastapi import HTTPException
    with pytest.raises(HTTPException): api._get_row(job['id'])
    with pytest.raises(HTTPException): publishing_api._get_job(job['id'])


def test_atomic_claim_and_failed_render(setup, monkeypatch):
    client, rows, _, _ = setup
    job = approve_story(setup,create(setup))
    entered = threading.Event(); release = threading.Event(); calls=[]
    def failed(*a,**k):
        calls.append(1); entered.set(); assert release.wait(5)
        raise RuntimeError('disk failure')
    monkeypatch.setattr(promo,'render_local_video',failed)
    with ThreadPoolExecutor() as pool:
        pending = pool.submit(client.post,path(job,'/render'))
        assert entered.wait(5)
        assert client.post(path(job,'/render')).status_code == 409
        release.set(); assert pending.result().status_code == 422
    assert len(calls)==1
    assert rows[job['id']]['content_package']['local_promo']['state']=='FAILED'
    assert client.get(path(job,'/video?export=true')).status_code==409


@pytest.mark.parametrize("first_succeeds", [True, False])
def test_expired_render_retry_fences_an_earlier_attempt(setup, monkeypatch, first_succeeds):
    client, rows, _, _ = setup
    job = approve_story(setup, create(setup))
    now = 1000
    monkeypatch.setattr(promo, "time", lambda: now)
    entered = threading.Event()
    release = threading.Event()
    attempts = []

    def render(source, audio, script, output, **kwargs):
        attempts.append(output)
        if len(attempts) == 1:
            entered.set()
            assert release.wait(10)
            if not first_succeeds:
                raise RuntimeError("Earlier attempt failed")
            output.write_bytes(b"old video")
        else:
            output.write_bytes(b"recovered video")
        return {"output_sha256": promo.sha(output.read_bytes())}

    monkeypatch.setattr(promo, "render_local_video", render)
    with ThreadPoolExecutor() as pool:
        original = pool.submit(client.post, path(job, "/render"))
        try:
            assert entered.wait(10)
            now += promo.RENDER_CLAIM_SECONDS - 1
            active = client.post(path(job, "/render"))
            assert active.status_code == 409
            assert active.headers["Retry-After"] == "1"
            assert client.put(path(job), json={**brief(), "expected_revision": 1}).status_code == 409
            assert client.get(path(job, "/video")).status_code == 409

            now += 1
            recovered = client.post(path(job, "/render"))
            assert recovered.status_code == 200, recovered.text
        finally:
            release.set()
        assert original.result().status_code == (409 if first_succeeds else 422)

    state = rows[job["id"]]["content_package"]["local_promo"]
    assert len(attempts) == 2 and attempts[0] != attempts[1]
    assert state["state"] == "READY" and "render_claim" not in state
    assert state["artifact"] == attempts[1].name
    assert client.get(path(job, "/video")).content == b"recovered video"
    assert client.get(path(job, "/video?export=true")).status_code == 409


def test_legacy_stranded_claim_can_be_retried(setup, monkeypatch):
    client, rows, _, _ = setup
    job = approve_story(setup, create(setup))
    rows[job["id"]]["content_package"]["local_promo"]["state"] = "RENDERING"

    def render(source, audio, script, output, **kwargs):
        output.write_bytes(b"legacy recovery")
        return {"output_sha256": promo.sha(output.read_bytes())}

    monkeypatch.setattr(promo, "render_local_video", render)
    response = client.post(path(job, "/render"))
    assert response.status_code == 200, response.text
    assert client.get(path(job, "/video")).content == b"legacy recovery"


def test_owner_can_revise_an_expired_render_without_using_old_media(setup, monkeypatch):
    client, rows, _, _ = setup
    job = approve_story(setup, create(setup))
    now = 1000
    monkeypatch.setattr(promo, "time", lambda: now)
    stored = rows[job["id"]]["content_package"]["local_promo"]
    stored.update(state="RENDERING", render_claim={"id": str(uuid4()), "expires_at": now})
    revised = client.put(path(job), json={**brief(), "expected_revision": 1, "hook": "Updated hook"})
    assert revised.status_code == 200, revised.text
    state = revised.json()["content_package"]["local_promo"]
    assert state["state"] == "DRAFT" and "render_claim" not in state
    assert state["brief"]["revision"] == 2 and state["storyboard_approval"] is None
    assert client.post(path(job, "/render")).status_code == 409


def test_missing_media_root_releases_claim_for_explicit_retry(setup, monkeypatch):
    client, rows, _, root = setup
    job = approve_story(setup, create(setup))
    monkeypatch.delenv("SOLOFORGE_PROMO_LOCAL_ROOT")
    assert client.post(path(job, "/render")).status_code == 503
    assert rows[job["id"]]["content_package"]["local_promo"]["state"] == "FAILED"

    def render(source, audio, script, output, **kwargs):
        output.write_bytes(b"recovered-render")
        return {"output_sha256": promo.sha(output.read_bytes())}

    monkeypatch.setenv("SOLOFORGE_PROMO_LOCAL_ROOT", str(root / "media"))
    monkeypatch.setattr(promo, "render_local_video", render)
    assert client.post(path(job, "/render")).status_code == 200


@pytest.mark.parametrize("mutation", ["missing", "replaced"])
def test_approved_narration_cannot_be_removed_or_replaced(setup, monkeypatch, mutation):
    client, rows, _, root = setup
    job = approve_story(setup, create(setup, {
        **brief(), "audio_base64": base64.b64encode(b"approved fixture").decode(),
    }))
    stored = rows[job["id"]]["content_package"]["local_promo"]
    if mutation == "missing":
        stored["audio"] = None
    else:
        (root / "media" / OWNER / job["id"] / stored["audio"]).write_bytes(b"replacement")

    def never_probe(*args, **kwargs):
        pytest.fail("Unapproved narration reached FFmpeg")

    monkeypatch.setattr(local_video, "_probe_media", never_probe)
    assert client.post(path(job, "/render")).status_code == 422
    assert rows[job["id"]]["content_package"]["local_promo"]["state"] == "FAILED"
    assert client.get(path(job, "/video")).status_code == 409


def test_local_audio_and_source_tampering(setup, monkeypatch):
    client, rows, _, root = setup
    audio = root/'voice.wav'
    with wave.open(str(audio),'wb') as wav:
        wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(16000)
        wav.writeframes(b''.join(struct.pack('<h', int(8000*math.sin(2*math.pi*440*i/16000))) for i in range(16000)))
    job = create(setup,{**brief(),'audio_base64':base64.b64encode(audio.read_bytes()).decode()})
    approve_story(setup,job)
    promo_data = job["content_package"]["local_promo"]
    stored_audio = root / "media" / OWNER / job["id"] / promo_data["audio"]
    approved_audio = audio.read_bytes()
    run = subprocess.run

    def replace_audio_during_encode(command, **kwargs):
        if command[0] == "ffmpeg" and "-vf" in command:
            encoder_input = Path(command[command.index("-vf") - 1])
            assert encoder_input != stored_audio
            stored_audio.write_bytes(b"temporary replacement")
            try:
                assert encoder_input.read_bytes() == approved_audio
                return run(command, **kwargs)
            finally:
                stored_audio.write_bytes(approved_audio)
        return run(command, **kwargs)

    monkeypatch.setattr(local_video.subprocess, "run", replace_audio_during_encode)
    r=client.post(path(job,'/render')); assert r.status_code==200,r.text
    p=r.json()['content_package']['local_promo']; assert p['qa']['narration_sha256']
    preview = client.get(path(job, '/video')); assert preview.status_code == 200
    audio_video = root/'local-audio-promo.mp4'; audio_video.write_bytes(preview.content)
    decoded = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(audio_video),
        '-t', '1', '-vn', '-ac', '1', '-ar', '16000', '-f', 's16le', '-'],
        check=True, capture_output=True, timeout=30).stdout
    assert max(abs(v[0]) for v in struct.iter_unpack('<h', decoded)) > 1000
    media=root/'media'/OWNER/job['id']
    (media/p['original']).write_bytes(b'corruption')
    assert client.get(path(job,'/video')).status_code==409


def test_long_audio_rejected_and_existing_output_preserved(setup):
    client, _, _, root=setup
    audio=root/'long.wav'
    with wave.open(str(audio),'wb') as wav:
        wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(8000);wav.writeframes(b'\0\0'*128000)
    job=create(setup,{**brief(),'audio_base64':base64.b64encode(audio.read_bytes()).decode()})
    approve_story(setup,job)
    assert client.post(path(job,'/render')).status_code==422
    assert client.get(path(job,'/video')).status_code==409


@pytest.mark.parametrize("mutation", ["copy", "storyboard", "output"])
def test_tampered_revision_or_artifact_never_exports(setup, monkeypatch, mutation):
    client, rows, _, root = setup
    def mock_render(source, audio, script, output, **kw):
        output.write_bytes(b'offline-render-fixture')
        return {'output_sha256': promo.sha(output.read_bytes())}
    monkeypatch.setattr(promo, 'render_local_video', mock_render)
    job = approve_story(setup, create(setup))
    r = client.post(path(job, '/render')); assert r.status_code == 200
    p = r.json()['content_package']['local_promo']
    review = {'revision':1,'sha256':p['output_sha256'],'approved':True}
    assert client.post(path(job,'/review'),json=review).status_code == 200
    if mutation == 'output':
        (root/'media'/OWNER/job['id']/p['artifact']).write_bytes(b'changed')
    elif mutation == 'copy':
        rows[job['id']]['content_package']['local_promo']['brief']['claims'] = ['unsupported replacement']
    else:
        rows[job['id']]['content_package']['local_promo']['storyboard']['scenes'][0]['text']='changed'
    assert client.get(path(job,'/video?export=true')).status_code == 409


def test_failed_persistence_never_exposes_artifact(setup, monkeypatch):
    client, rows, _, _ = setup
    job=approve_story(setup,create(setup))
    real_patch=api._patch_job
    def patch(job_id, body, **kwargs):
        if body.get('content_package',{}).get('local_promo',{}).get('state')=='READY':
            raise RuntimeError('offline persistence failure')
        return real_patch(job_id,body,**kwargs)
    def render(source,audio,script,output,**kw):
        output.write_bytes(b'complete-but-not-committed')
        return {'output_sha256':promo.sha(output.read_bytes())}
    monkeypatch.setattr(api,'_patch_job',patch)
    monkeypatch.setattr(promo,'render_local_video',render)
    assert client.post(path(job,'/render')).status_code==422
    assert client.get(path(job,'/video')).status_code==409


def test_revocation_during_render_prevents_finalization(setup, monkeypatch):
    client, rows, session, _=setup
    job=approve_story(setup,create(setup))
    def render(source,audio,script,output,**kw):
        output.write_bytes(b'complete')
        session['status']='revoked'
        return {'output_sha256':promo.sha(output.read_bytes())}
    monkeypatch.setattr(promo,'render_local_video',render)
    assert client.post(path(job,'/render')).status_code==401
    assert rows[job['id']]['content_package']['local_promo']['state']=='RENDERING'
    assert client.get(path(job,'/video')).status_code==401


def test_corrupt_source_before_render_fails_closed(setup):
    client, rows, _, root=setup
    job=approve_story(setup,create(setup))
    p=job['content_package']['local_promo']
    (root/'media'/OWNER/job['id']/p['original']).write_bytes(b'corrupt')
    assert client.post(path(job,'/render')).status_code==422
    assert client.get(path(job,'/video')).status_code==409


def test_unavailable_artifact_returns_actionable_conflict(setup, monkeypatch):
    client, rows, _, root = setup
    def mock_render(source, audio, script, output, **kw):
        output.write_bytes(b'offline-render-fixture')
        return {'output_sha256': promo.sha(output.read_bytes())}
    monkeypatch.setattr(promo, 'render_local_video', mock_render)
    job = approve_story(setup, create(setup))
    rendered = client.post(path(job, '/render'))
    assert rendered.status_code == 200
    artifact_name = rendered.json()['content_package']['local_promo']['artifact']
    real_read = Path.read_bytes
    def unavailable(file):
        if file.name == artifact_name:
            raise FileNotFoundError('offline unavailable media fixture')
        return real_read(file)
    monkeypatch.setattr(Path, 'read_bytes', unavailable)
    response = client.get(path(job, '/video'))
    assert response.status_code == 409
    assert 'unavailable' in response.json()['detail'].lower()


def test_product_promo_disabled_by_default_blocks_all_routes(setup, monkeypatch):
    client, rows, _, _ = setup
    job = create(setup)
    monkeypatch.delenv('SOLOFORGE_PRODUCT_PROMO_ENABLED', raising=False)
    base = path(job)
    calls = [
        ('POST', '/v1/content-jobs/local-promo'),
        ('GET', '/v1/content-jobs/local-promo/jobs'),
        ('GET', base),
        ('PUT', base),
        ('POST', base + '/storyboard-review'),
        ('POST', base + '/render'),
        ('POST', base + '/review'),
        ('GET', base + '/video'),
        ('GET', base + '/video?export=true'),
        ('GET', base + '/original'),
    ]
    before = deepcopy(rows)
    for method, url in calls:
        response = client.request(method, url)
        assert response.status_code == 404, (method, url, response.text)
    assert rows == before
    monkeypatch.setenv('SOLOFORGE_PRODUCT_PROMO_ENABLED', 'false')
    assert client.get(base + '/video').status_code == 404
    monkeypatch.setenv('SOLOFORGE_PRODUCT_PROMO_ENABLED', 'TRUE')
    assert client.get(base).status_code == 200
