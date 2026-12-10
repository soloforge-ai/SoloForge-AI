"""The retired publishing routes stay absent from the application."""

from unittest.mock import Mock
from urllib import request

from fastapi.testclient import TestClient

from backend import analytics_api
from main import app


def test_retired_routes_are_absent_even_with_legacy_settings(monkeypatch):
    monkeypatch.setenv("PUBLORA_API_KEY", "obsolete-test-key")
    network = Mock(side_effect=AssertionError("A retired route performed network I/O"))
    database = Mock(side_effect=AssertionError("A retired route accessed stored data"))
    monkeypatch.setattr(request, "urlopen", network)
    monkeypatch.setattr(analytics_api, "_supabase_request", database)

    with TestClient(app, backend_options={"use_uvloop": True}) as client:
        routes = (
            ("GET", "/v1/publishing/connections"),
            ("POST", "/v1/publishing/job-1/publish-now"),
            ("POST", "/v1/publishing/job-1/schedule"),
            ("GET", "/v1/analytics/providers"),
            ("POST", "/v1/analytics/jobs/job-1/sync-provider"),
        )
        paths = client.get("/openapi.json").json()["paths"]
        assert not any(path.startswith("/v1/publishing") for path in paths)
        assert "/v1/analytics/providers" not in paths
        assert "/v1/analytics/jobs/{job_id}/sync-provider" not in paths
        for method, path in routes:
            assert client.request(method, path, headers={"Authorization": "Bearer obsolete-session"}).status_code == 404
    network.assert_not_called()
    database.assert_not_called()
