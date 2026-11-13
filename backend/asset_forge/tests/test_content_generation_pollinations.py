from __future__ import annotations

import json
import socket
import urllib.error

import pytest

from backend.asset_forge.backend import content_generation
from backend.asset_forge.backend import content_jobs_api


TEST_KEY = "sk_offline_test_key"
EXPECTED_MODEL = "openai/gpt-5.4-nano"
ENDPOINT = "https://gen.pollinations.ai/v1/chat/completions"


class _FakeResponse:
    def __init__(self, value: dict[str, object]) -> None:
        self._body = json.dumps(value, ensure_ascii=False).encode("utf-8")

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *_args: object) -> bool:
        return False

    def read(self) -> bytes:
        return self._body


def _configure_pollinations(monkeypatch: pytest.MonkeyPatch) -> None:
    for _provider, key_env, _model_env, _default_model, _endpoint in content_generation.PROVIDERS:
        monkeypatch.delenv(key_env, raising=False)
    monkeypatch.setenv("POLLINATIONS_API_KEY", TEST_KEY)
    monkeypatch.setenv("POLLINATIONS_TEXT_ENABLED", "true")
    monkeypatch.setenv("POLLINATIONS_TEXT_MODEL", EXPECTED_MODEL)
    monkeypatch.setattr(content_generation, "require_generation_execution", lambda: None)


def _response() -> _FakeResponse:
    return _FakeResponse({
        "choices": [{
            "message": {
                "content": json.dumps({
                    "hook": "Telegram Bot ทำงานอะไรได้บ้าง?",
                    "script": "Telegram Bot ช่วยจัดการ automation workflow",
                    "caption": "Telegram Bot สำหรับ automation workflow",
                    "cta": "ดูตัวอย่าง workflow",
                    "onscreen_text": ["Telegram Bot"],
                    "visual_prompt": "A Telegram automation workflow",
                    "motion_prompt": "",
                    "risk_level": "LOW",
                }, ensure_ascii=False),
            },
        }],
    })


def test_selected_job_uses_pollinations_chat_and_saves_review_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_pollinations(monkeypatch)
    calls = []

    def fake_transport(request, *, timeout):
        calls.append((request, timeout))
        return _response()

    monkeypatch.setattr(content_generation.urllib.request, "urlopen", fake_transport)
    monkeypatch.setattr(
        content_generation,
        "feedback_for_candidate",
        lambda **_kwargs: {
            "state": "INSUFFICIENT_DATA",
            "version": "offline-test",
            "sample_size": 0,
        },
    )
    monkeypatch.setattr(content_generation, "_send_telegram", lambda _text: None)
    updates = []
    monkeypatch.setattr(
        content_generation,
        "_supabase_request",
        lambda method, path, body=None, **_kwargs: updates.append((method, path, body)) or [],
    )
    selected_job = {
        "id": "selected-job",
        "status": "GENERATING",
        "retry_count": 0,
        "idea": "Telegram Bot automation",
        "content_package": {
            "format": "carousel",
            "target_platforms": ["facebook"],
            "generation_brief": {"hook_direction": "Start with a useful example"},
        },
    }

    assert content_generation._process_claimed_job(selected_job) is True
    assert len(calls) == 1
    request, timeout = calls[0]
    assert request.full_url == ENDPOINT
    assert request.method == "POST"
    assert request.get_header("Authorization") == f"Bearer {TEST_KEY}"
    assert timeout == 60
    payload = json.loads(request.data.decode("utf-8"))
    assert payload["model"] == EXPECTED_MODEL
    assert payload["messages"][0]["role"] == "system"
    user_message = payload["messages"][1]["content"]
    assert '"format": "carousel"' in user_message
    assert '"target_platforms": ["facebook"]' in user_message
    assert "Start with a useful example" in user_message

    method, path, saved = updates[0]
    assert method == "PATCH"
    assert "id=eq.selected-job&status=eq.GENERATING" in path
    assert saved["status"] == "READY_FOR_REVIEW"
    assert saved["generator_provider"] == "pollinations"
    assert saved["generator_model"] == EXPECTED_MODEL


@pytest.mark.parametrize(
    ("status", "message"),
    [
        (400, "model or request was rejected"),
        (401, "key authentication or model permission"),
        (403, "key authentication or model permission"),
        (402, "key budget or available Pollen"),
        (404, "model or request was rejected"),
        (429, "rate limit or key budget"),
        (503, "provider returned HTTP 503"),
    ],
)
def test_pollinations_http_errors_are_actionable_and_never_retried(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    status: int,
    message: str,
) -> None:
    _configure_pollinations(monkeypatch)
    calls = 0

    def fail_request(_request, *, timeout):
        nonlocal calls
        calls += 1
        raise urllib.error.HTTPError(
            ENDPOINT,
            status,
            "Provider error containing a private value",
            None,
            None,
        )

    monkeypatch.setattr(content_generation.urllib.request, "urlopen", fail_request)

    with pytest.raises(content_generation.PollinationsGenerationError) as error:
        content_generation._call_provider(
            "Telegram Bot automation",
            {"format": "question_post", "target_platforms": ["facebook"]},
        )

    assert message in str(error.value)
    assert "no automatic retry" in str(error.value)
    assert TEST_KEY not in str(error.value)
    assert TEST_KEY not in capsys.readouterr().out
    assert calls == 1


@pytest.mark.parametrize(
    "timeout_error",
    [
        lambda: TimeoutError("timed out"),
        lambda: urllib.error.URLError(socket.timeout("timed out")),
        lambda: urllib.error.URLError("timed out"),
    ],
)
def test_pollinations_timeout_does_not_retry_ambiguous_request(
    monkeypatch: pytest.MonkeyPatch,
    timeout_error,
) -> None:
    _configure_pollinations(monkeypatch)
    calls = 0

    def timeout_request(_request, *, timeout):
        nonlocal calls
        calls += 1
        raise timeout_error()

    monkeypatch.setattr(content_generation.urllib.request, "urlopen", timeout_request)

    with pytest.raises(content_generation.PollinationsGenerationError) as error:
        content_generation._call_provider("Telegram Bot automation")

    assert "charge outcome may be unknown" in str(error.value)
    assert TEST_KEY not in str(error.value)
    assert calls == 1


def test_pollinations_invalid_response_is_not_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_pollinations(monkeypatch)
    calls = 0

    def invalid_response(_request, *, timeout):
        nonlocal calls
        calls += 1
        return _FakeResponse({
            "choices": [{"message": {"content": "not valid JSON"}}],
        })

    monkeypatch.setattr(content_generation.urllib.request, "urlopen", invalid_response)

    with pytest.raises(content_generation.PollinationsGenerationError) as error:
        content_generation._call_provider("Telegram Bot automation")

    assert "invalid response" in str(error.value)
    assert calls == 1


def test_pollinations_publishable_key_is_not_sent_as_generation_credential(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_pollinations(monkeypatch)
    monkeypatch.setenv("POLLINATIONS_API_KEY", "pk_offline_app_key")

    def reject_request(*_args, **_kwargs):
        pytest.fail("A Pollinations App Key must not reach the generation endpoint")

    monkeypatch.setattr(content_generation.urllib.request, "urlopen", reject_request)

    assert content_generation._call_provider("Telegram Bot automation") is None


def test_pollinations_error_fails_selected_job_without_leaking_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_pollinations(monkeypatch)
    monkeypatch.setattr(
        content_generation.urllib.request,
        "urlopen",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            urllib.error.HTTPError(ENDPOINT, 401, "Unauthorized", None, None)
        ),
    )
    monkeypatch.setattr(
        content_generation,
        "feedback_for_candidate",
        lambda **_kwargs: {"state": "INSUFFICIENT_DATA", "sample_size": 0},
    )
    updates = []
    monkeypatch.setattr(
        content_generation,
        "_supabase_request",
        lambda method, path, body=None, **_kwargs: updates.append(body) or [],
    )

    result = content_generation._process_claimed_job({
        "id": "selected-job",
        "status": "GENERATING",
        "retry_count": 0,
        "idea": "Telegram Bot automation",
        "content_package": {"format": "question_post", "target_platforms": ["facebook"]},
    })

    assert result is False
    assert updates[0]["status"] == "GENERATION_FAILED"
    assert updates[0]["retry_count"] == 1
    assert updates[0]["error_message"].startswith("Pollinations:")
    assert "authentication" in updates[0]["error_message"]
    assert TEST_KEY not in updates[0]["error_message"]


def test_get_content_job_returns_sanitized_provider_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    message = "Pollinations: key authentication or model permission was rejected"
    requested_paths = []
    monkeypatch.setattr(content_jobs_api, "_require_session", lambda _value: None)

    def fetch_job(method, path, **_kwargs):
        requested_paths.append((method, path))
        return [{
            "id": "selected-job",
            "idea": "Telegram Bot automation",
            "status": "GENERATION_FAILED",
            "content_package": {},
            "error_message": message,
        }]

    monkeypatch.setattr(content_jobs_api, "_supabase_request", fetch_job)

    job = content_jobs_api.get_content_job("selected-job", authorization=None)

    assert job["error_message"] == message
    assert requested_paths[0][0] == "GET"
    assert "error_message" in requested_paths[0][1]
