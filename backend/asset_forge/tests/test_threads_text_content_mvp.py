"""Offline contracts and vertical slice; fakes never ship in application code."""
from copy import deepcopy
import json
import socket
from urllib.parse import parse_qs
import urllib.request

from fastapi import BackgroundTasks, HTTPException
from pydantic import ValidationError
import pytest

from backend import content_generation as generation, content_jobs_api as jobs
from backend import content_intake, execution_policy
from backend.content_spec import ContentSpec, TextSequence


SPEC = {"version": 1, "platform": "threads", "channel_id": "@aiaize",
        "media_type": "text", "post_count": 5, "sequence_type": "connected",
        "content_constraints": ["Do not invent personal experience"]}
IDEA = "Telegram Bot automation: ทดลองทำไม before after"
POSTS = [
    {"position": 1, "text": "Telegram Bot automation starts with one repeated task."},
    {"position": 2, "text": "For that task, first write down its inputs and expected result."},
    {"position": 3, "text": "Next connect those inputs to a small test bot using fake data."},
    {"position": 4, "text": "Review the bot's result and repair errors before trusting it."},
    {"position": 5, "text": "Start with that one verified task, then decide what to automate next."},
]


@pytest.fixture(autouse=True)
def no_external_effects(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected network, provider or pipeline execution")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    for module in (jobs, generation):
        monkeypatch.setattr(module, "_supabase_request", forbidden)
    for name in ("process_asset_job", "process_video_asset_job", "process_audio_ready_job",
                 "route_approved_job", "_continue_approved_job", "_resume_job"):
        monkeypatch.setattr(jobs, name, forbidden)
    monkeypatch.setattr(generation, "_send_telegram", forbidden)
    monkeypatch.setattr(generation, "feedback_for_candidate", forbidden)
    monkeypatch.setenv("SOLOFORGE_RUN_EMBEDDED_WORKERS", "false")
    monkeypatch.setenv("SOLOFORGE_RUN_DEDICATED_WORKERS", "false")
    for name in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "POLLINATIONS_API_KEY"):
        monkeypatch.delenv(name, raising=False)


class MemoryJobs:
    """Minimal fake of existing PostgREST contract, including atomic filters."""
    def __init__(self):
        self.row = None
        self.events = []
        self.conflict = False

    def request(self, method, path, body=None, prefer=None, **kwargs):
        table, _, query = path.partition("?")
        filters = parse_qs(query)
        if table == "content_job_events" and method == "POST":
            self.events.append(deepcopy(body))
            return None
        assert table == "content_jobs", path
        if method == "POST":
            self.row = {"id": "job-1", **deepcopy(body)}
            return [deepcopy(self.row)]
        matched = self.row is not None
        for key in ("id", "status", "content_package"):
            if key in filters:
                expected = filters[key][0]
                assert expected.startswith("eq.")
                expected = expected[3:]
                if key == "content_package":
                    expected = json.loads(expected)
                matched = matched and self.row.get(key) == expected
        if method == "GET":
            return [deepcopy(self.row)] if matched else []
        assert method == "PATCH", method
        if not matched or self.conflict:
            return []
        self.row.update(deepcopy(body))
        return [deepcopy(self.row)]


@pytest.fixture
def store(monkeypatch):
    memory = MemoryJobs()
    monkeypatch.setattr(jobs, "_require_session", lambda _: None)
    monkeypatch.setattr(jobs, "_supabase_request", memory.request)
    monkeypatch.setattr(generation, "_supabase_request", memory.request)
    return memory


def save_idea():
    return jobs.create_from_idea(jobs.IdeaCreateRequest(
        idea=IDEA, content_spec=SPEC, recommendation_id="short_video_demo", action="save",
    ), BackgroundTasks(), "Bearer offline-owner")


def generated_draft(store, monkeypatch):
    save_idea()
    store.row["status"] = "SELECTED"
    monkeypatch.setattr(generation, "generation_execution_authorized", lambda: True)
    monkeypatch.setattr(generation, "_call_provider", lambda *args: (
        {"posts": deepcopy(POSTS), "content_spec": {"platform": "tiktok"},
         "draft_revision": 999, "needs_video": True}, "test-only-fake", "fixture",
    ))
    assert generation.process_selected_job("job-1")
    return deepcopy(store.row)


def test_offline_api_generation_edit_save_reopen_slice(store, monkeypatch):
    monkeypatch.setattr(jobs, "require_generation_execution", lambda: None)
    monkeypatch.setattr(generation, "generation_execution_authorized", lambda: True)
    monkeypatch.setattr(generation, "_call_provider", lambda *args: (
        {"posts": deepcopy(POSTS)}, "test-only-fake", "fixture"))
    tasks = BackgroundTasks()
    created = jobs.create_from_idea(jobs.IdeaCreateRequest(
        idea=IDEA, content_spec=SPEC, action="generate"), tasks, "Bearer offline")
    assert created["status"] == "SELECTED"
    assert len(tasks.tasks) == 1
    task = tasks.tasks[0]
    assert task.func(*task.args, **task.kwargs)
    current = jobs.get_content_job("job-1", "Bearer offline")
    assert current["status"] == "READY_FOR_REVIEW"
    assert current["content_package"]["draft_revision"] == 1
    changed = deepcopy(POSTS)
    changed[2]["text"] += " Keep the test offline."
    saved = jobs.update_content_draft("job-1", jobs.ContentDraftUpdate(
        posts=changed, expected_revision=1), "Bearer offline")
    assert saved["content_package"]["draft_revision"] == 2
    listed = jobs.list_content_jobs(limit=100, authorization="Bearer offline")["items"][0]
    reopened = jobs.get_content_job(listed["id"], "Bearer offline")
    assert reopened["content_package"]["posts"] == changed
    assert reopened["content_package"]["content_spec"] == SPEC
    changed[4]["text"] += " Save again."
    assert jobs.update_content_draft("job-1", jobs.ContentDraftUpdate(
        posts=changed, expected_revision=2), "Bearer offline")["content_package"]["draft_revision"] == 3


@pytest.mark.parametrize("posts", [
    POSTS[:4], POSTS + [POSTS[0]], None, {}, "five",
    [{**post, "text": " "} for post in POSTS],
    [{**post, "position": 1} for post in POSTS], list(reversed(POSTS)),
    [{**post, "text": None} for post in POSTS],
    [{**post, "position": str(post["position"])} for post in POSTS],
    [{**post, "text": "x" * 501} for post in POSTS],
])
def test_reject_invalid_sequences(posts):
    with pytest.raises(ValidationError):
        TextSequence.model_validate({"posts": posts})


@pytest.mark.parametrize("change", [
    {"version": 2}, {"version": True}, {"platform": "tiktok"}, {"channel_id": "@other"},
    {"media_type": "video"}, {"post_count": 4}, {"post_count": "5"},
    {"sequence_type": "captions"}, {"content_constraints": [""]}, {"unlock": True},
])
def test_reject_unsupported_settings(change):
    with pytest.raises(ValidationError):
        ContentSpec.model_validate({**SPEC, **change})


def test_explicit_spec_overrides_recommendation_and_provider(store, monkeypatch):
    row = generated_draft(store, monkeypatch)
    assert row["publish_platform"] == "threads"
    assert row["content_package"]["content_spec"] == SPEC
    assert row["content_package"]["draft_revision"] == 1
    assert row["content_package"]["needs_video"] is False
    assert row["content_package"]["posts"] == POSTS
    result = content_intake.recommend_formats(IDEA, ContentSpec.model_validate(SPEC))
    assert [option["id"] for option in result["options"]] == ["text_sequence"]
    assert content_intake.recommend_formats(IDEA)["recommended_format"] == "short_video_demo"
    assert result["miniboss"] == content_intake.score_idea(IDEA)
    with pytest.raises(ValidationError):
        jobs.IdeaCreateRequest(idea=IDEA, action="save")


def test_stale_clients_and_atomic_conflict_cannot_overwrite(store, monkeypatch):
    generated_draft(store, monkeypatch)
    request = jobs.ContentDraftUpdate(posts=POSTS, expected_revision=1)
    jobs.update_content_draft("job-1", request, "Bearer offline")
    before = deepcopy(store.row)
    with pytest.raises(HTTPException) as error:
        jobs.update_content_draft("job-1", request, "Bearer offline")
    assert error.value.status_code == 409
    assert store.row == before
    store.conflict = True
    with pytest.raises(HTTPException) as error:
        jobs.update_content_draft("job-1", jobs.ContentDraftUpdate(
            posts=POSTS, expected_revision=2), "Bearer offline")
    assert error.value.status_code == 409
    assert store.row == before


def test_revision_required_and_no_scalar_or_spec_mutation(store, monkeypatch):
    generated_draft(store, monkeypatch)
    for raw in ({"posts": POSTS}, {"posts": POSTS, "expected_revision": 1, "caption": "override"}):
        with pytest.raises(HTTPException) as error:
            jobs.update_content_draft("job-1", jobs.ContentDraftUpdate(**raw), "Bearer offline")
        assert error.value.status_code == 422
    assert store.row["content_package"]["draft_revision"] == 1
    for key, value in (("content_spec", {}), ("draft_revision", 999), ("content_package", {})):
        with pytest.raises(ValidationError):
            jobs.ContentDraftUpdate(posts=POSTS, expected_revision=1, **{key: value})


def test_save_idea_has_no_generation_task_and_regenerate_keeps_existing_posts(store, monkeypatch):
    tasks = BackgroundTasks()
    row = jobs.create_from_idea(jobs.IdeaCreateRequest(
        idea=IDEA, content_spec=SPEC, action="save"), tasks, "Bearer offline")
    assert row["status"] == "BACKLOG"
    assert row["content_package"]["draft_revision"] == 0
    assert "posts" not in row["content_package"]
    assert tasks.tasks == []
    generated_draft(store, monkeypatch)
    previous = deepcopy(store.row["content_package"])
    monkeypatch.setattr(jobs, "require_generation_execution", lambda: None)
    selected = jobs.regenerate_content_job("job-1", tasks, "Bearer offline")
    assert selected["status"] == "SELECTED"
    assert selected["content_package"] == previous
    assert len(tasks.tasks) == 1  # Do not dispatch; all execution is test-only.


def test_non_owner_and_locked_regeneration_do_not_mutate(store, monkeypatch):
    save_idea()
    before = deepcopy(store.row)
    def deny(_):
        raise HTTPException(401, "Unauthorized")
    monkeypatch.setattr(jobs, "_require_session", deny)
    with pytest.raises(HTTPException) as error:
        jobs.update_content_draft("job-1", jobs.ContentDraftUpdate(posts=POSTS, expected_revision=0), None)
    assert error.value.status_code == 401
    monkeypatch.setattr(jobs, "_require_session", lambda _: None)
    tasks = BackgroundTasks()
    with pytest.raises(HTTPException) as error:
        jobs.regenerate_content_job("job-1", tasks, "Bearer offline")
    assert error.value.status_code == 503
    assert store.row == before and not tasks.tasks


@pytest.mark.parametrize("output", [None, {"posts": POSTS[:4]}, {"posts": []}])
def test_failed_generation_preserves_previous_draft_and_remains_editable(store, monkeypatch, output):
    generated_draft(store, monkeypatch)
    previous = deepcopy(store.row["content_package"])
    store.row["status"] = "SELECTED"
    monkeypatch.setattr(generation, "_call_provider", lambda *args:
        None if output is None else (output, "test-only-fake", "fixture"))
    assert generation.process_selected_job("job-1") is False
    assert store.row["status"] == "GENERATION_FAILED"
    assert store.row["content_package"] == previous
    jobs.update_content_draft("job-1", jobs.ContentDraftUpdate(posts=POSTS, expected_revision=1), "Bearer offline")
    assert store.row["content_package"]["draft_revision"] == 2


def test_generation_completion_conflict_preserves_newer_draft(store, monkeypatch):
    generated_draft(store, monkeypatch)
    store.row["status"] = "GENERATING"
    claimed = deepcopy(store.row)
    store.row["content_package"]["draft_revision"] = 9
    newer = deepcopy(store.row)
    assert generation._process_claimed_job(claimed) is False
    assert store.row == newer


def test_parser_and_prompt_contract():
    spec = ContentSpec.model_validate(SPEC)
    assert generation._extract_json(json.dumps({"posts": POSTS, "content_spec": {}}), spec) == {"posts": POSTS}
    for output in ('{"posts":', '[]', '{}', '```json\n{}\n```'):
        with pytest.raises(ValueError):
            generation._extract_json(output, spec)
    assert "opening → development → conclusion" in generation.SEQUENCE_PROMPT
    assert "not be an unrelated caption" in generation.SEQUENCE_PROMPT


def test_real_closed_policy_denies_before_write_or_provider(monkeypatch):
    monkeypatch.setattr(jobs, "_require_session", lambda _: None)
    assert execution_policy.generation_execution_authorized() is False
    tasks = BackgroundTasks()
    with pytest.raises(HTTPException) as error:
        jobs.create_from_idea(jobs.IdeaCreateRequest(idea=IDEA, content_spec=SPEC), tasks, "Bearer offline")
    assert error.value.status_code == 503
    assert not tasks.tasks
    assert generation.process_selected_job("job-1") is False
    with pytest.raises(HTTPException) as error:
        generation._call_provider(IDEA, {"content_spec": SPEC})
    assert error.value.status_code == 503


def test_no_approve_dispatch_for_sequence(store):
    save_idea()
    store.row["status"] = "READY_FOR_REVIEW"
    tasks = BackgroundTasks()
    with pytest.raises(HTTPException) as error:
        jobs.approve_content_job("job-1", tasks, "Bearer offline")
    assert error.value.status_code == 409
    assert not tasks.tasks


def test_provider_transport_is_mocked_once_and_respects_spec(monkeypatch):
    monkeypatch.setattr(generation, "require_generation_execution", lambda: None)
    monkeypatch.setenv("GEMINI_API_KEY", "fake-only")
    sent = []
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self): return json.dumps({"choices": [{"message": {"content": json.dumps({"posts": POSTS})}}]}).encode()
    def fake_send(request, **kwargs):
        sent.append(json.loads(request.data))
        return Response()
    monkeypatch.setattr(urllib.request, "urlopen", fake_send)
    assert generation._call_provider(IDEA, {"content_spec": SPEC})[0] == {"posts": POSTS}
    assert len(sent) == 1
    assert SPEC["content_constraints"][0] in sent[0]["messages"][1]["content"]
    def fail_send(*args, **kwargs):
        sent.append("failed")
        raise TimeoutError("ambiguous test outcome")
    monkeypatch.setattr(urllib.request, "urlopen", fail_send)
    with pytest.raises(generation.NonRetryableGenerationError):
        generation._call_provider(IDEA, {"content_spec": SPEC})
    assert sent[-1] == "failed" and len(sent) == 2
