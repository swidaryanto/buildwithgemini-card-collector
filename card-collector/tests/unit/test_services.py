"""Unit tests for process-wide session and artifact service selection."""

from unittest.mock import MagicMock, patch

import pytest

from app.app_utils import services

_SERVICE_ENV_VARS = (
    "SESSION_SERVICE_URI",
    "GOOGLE_CLOUD_AGENT_ENGINE_ID",
    "GOOGLE_CLOUD_PROJECT",
    "GOOGLE_CLOUD_AGENT_ENGINE_LOCATION",
    "GOOGLE_CLOUD_LOCATION",
    "LOGS_BUCKET_NAME",
)


@pytest.fixture(autouse=True)
def _reset_service_caches():
    services.get_session_service.cache_clear()
    services.get_artifact_service.cache_clear()
    yield
    services.get_session_service.cache_clear()
    services.get_artifact_service.cache_clear()


def _clear_service_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _SERVICE_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def test_session_service_prefers_explicit_uri(monkeypatch: pytest.MonkeyPatch):
    _clear_service_env(monkeypatch)
    monkeypatch.setenv("SESSION_SERVICE_URI", "memory://")
    monkeypatch.setenv("GOOGLE_CLOUD_AGENT_ENGINE_ID", "engine-1")
    sentinel = object()

    with patch(
        "app.app_utils.services.create_session_service_from_options",
        return_value=sentinel,
    ) as factory:
        assert services.get_session_service() is sentinel

    factory.assert_called_once_with(
        base_dir=services._AGENT_DIR, session_service_uri="memory://"
    )


def test_session_service_uses_engine_location_for_vertex(
    monkeypatch: pytest.MonkeyPatch,
):
    _clear_service_env(monkeypatch)
    monkeypatch.setenv("GOOGLE_CLOUD_AGENT_ENGINE_ID", "engine-1")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "proj-1")
    monkeypatch.setenv("GOOGLE_CLOUD_AGENT_ENGINE_LOCATION", "europe-west1")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "global")

    with patch(
        "google.adk.sessions.vertex_ai_session_service.VertexAiSessionService"
    ) as vertex_cls:
        vertex_cls.return_value = MagicMock()
        services.get_session_service()

    vertex_cls.assert_called_once_with(
        project="proj-1",
        location="europe-west1",
        agent_engine_id="engine-1",
    )


def test_session_service_defaults_engine_location_when_model_location_is_global(
    monkeypatch: pytest.MonkeyPatch,
):
    _clear_service_env(monkeypatch)
    monkeypatch.setenv("GOOGLE_CLOUD_AGENT_ENGINE_ID", "engine-1")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "proj-1")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "global")

    with patch(
        "google.adk.sessions.vertex_ai_session_service.VertexAiSessionService"
    ) as vertex_cls:
        vertex_cls.return_value = MagicMock()
        services.get_session_service()

    vertex_cls.assert_called_once_with(
        project="proj-1",
        location="us-east1",
        agent_engine_id="engine-1",
    )


def test_session_service_falls_back_to_in_memory(monkeypatch: pytest.MonkeyPatch):
    _clear_service_env(monkeypatch)

    with patch(
        "google.adk.sessions.in_memory_session_service.InMemorySessionService"
    ) as memory_cls:
        sentinel = MagicMock()
        memory_cls.return_value = sentinel
        assert services.get_session_service() is sentinel

    memory_cls.assert_called_once_with()


def test_artifact_service_uses_gcs_when_bucket_is_set(
    monkeypatch: pytest.MonkeyPatch,
):
    _clear_service_env(monkeypatch)
    monkeypatch.setenv("LOGS_BUCKET_NAME", "session-logs")

    with patch("app.app_utils.services.GcsArtifactService") as gcs_cls:
        sentinel = MagicMock()
        gcs_cls.return_value = sentinel
        assert services.get_artifact_service() is sentinel

    gcs_cls.assert_called_once_with(bucket_name="session-logs")


def test_artifact_service_falls_back_to_in_memory(monkeypatch: pytest.MonkeyPatch):
    _clear_service_env(monkeypatch)

    with patch("app.app_utils.services.InMemoryArtifactService") as memory_cls:
        sentinel = MagicMock()
        memory_cls.return_value = sentinel
        assert services.get_artifact_service() is sentinel

    memory_cls.assert_called_once_with()
