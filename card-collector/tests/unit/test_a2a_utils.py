"""Unit tests for A2A URL resolution, version inference, and card compat."""

import pytest
from a2a.types import AgentCapabilities, AgentCard, AgentInterface
from starlette.requests import Request

from app.app_utils.a2a import (
    _A2AServerCallContextBuilder,
    _add_v0_3_compat_interface,
    _default_capabilities,
    _resolve_app_url,
)

_APP_URL_ENV_VARS = (
    "APP_URL",
    "GOOGLE_CLOUD_AGENT_ENGINE_ID",
    "GOOGLE_CLOUD_PROJECT",
    "GOOGLE_CLOUD_AGENT_ENGINE_LOCATION",
)


def _clear_app_url_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _APP_URL_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def _jsonrpc_request(
    *,
    headers: list[tuple[bytes, bytes]] | None = None,
    json_body: dict | None = None,
) -> Request:
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/a2a/app",
        "raw_path": b"/a2a/app",
        "query_string": b"",
        "headers": headers or [(b"content-type", b"application/json")],
        "client": ("127.0.0.1", 123),
        "server": ("127.0.0.1", 80),
    }
    request = Request(scope)
    if json_body is not None:
        # Starlette caches parsed JSON on the request after await request.json().
        request._json = json_body
    return request


def _agent_card(*, interfaces: list[AgentInterface] | None = None) -> AgentCard:
    return AgentCard(
        name="card-collector",
        description="TCG companion",
        version="0.1.0",
        capabilities=AgentCapabilities(),
        default_input_modes=["text"],
        default_output_modes=["text"],
        skills=[],
        supported_interfaces=interfaces or [],
    )


def test_resolve_app_url_prefers_explicit_argument(monkeypatch: pytest.MonkeyPatch):
    _clear_app_url_env(monkeypatch)
    monkeypatch.setenv("APP_URL", "https://from-env.example")
    assert _resolve_app_url("https://explicit.example") == "https://explicit.example"


def test_resolve_app_url_uses_app_url_env(monkeypatch: pytest.MonkeyPatch):
    _clear_app_url_env(monkeypatch)
    monkeypatch.setenv("APP_URL", "https://from-env.example")
    monkeypatch.setenv("GOOGLE_CLOUD_AGENT_ENGINE_ID", "engine-1")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "proj-1")
    assert _resolve_app_url(None) == "https://from-env.example"


def test_resolve_app_url_builds_agent_runtime_passthrough(
    monkeypatch: pytest.MonkeyPatch,
):
    _clear_app_url_env(monkeypatch)
    monkeypatch.setenv("GOOGLE_CLOUD_AGENT_ENGINE_ID", "5848463976349827072")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "qwiklabs-gcp-04-b661fd22d876")
    monkeypatch.setenv("GOOGLE_CLOUD_AGENT_ENGINE_LOCATION", "us-east1")
    assert _resolve_app_url(None) == (
        "https://us-east1-aiplatform.googleapis.com/reasoningEngines/v1"
        "/projects/qwiklabs-gcp-04-b661fd22d876/locations/us-east1"
        "/reasoningEngines/5848463976349827072/api"
    )


def test_resolve_app_url_defaults_engine_location_to_us_east1(
    monkeypatch: pytest.MonkeyPatch,
):
    _clear_app_url_env(monkeypatch)
    monkeypatch.setenv("GOOGLE_CLOUD_AGENT_ENGINE_ID", "engine-1")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "proj-1")
    assert "https://us-east1-aiplatform.googleapis.com/" in _resolve_app_url(None)


def test_resolve_app_url_falls_back_to_local_default(monkeypatch: pytest.MonkeyPatch):
    _clear_app_url_env(monkeypatch)
    monkeypatch.setenv("GOOGLE_CLOUD_AGENT_ENGINE_ID", "engine-1")
    assert _resolve_app_url(None) == "http://0.0.0.0:8000"


def test_context_builder_keeps_existing_a2a_version_header():
    request = _jsonrpc_request(
        headers=[
            (b"content-type", b"application/json"),
            (b"a2a-version", b"0.3"),
        ],
        json_body={"method": "SendMessage"},
    )
    context = _A2AServerCallContextBuilder().build(request)
    assert context.state["headers"]["A2A-Version"] == "0.3"


def test_context_builder_infers_v0_3_from_slash_method():
    request = _jsonrpc_request(json_body={"method": "message/send"})
    context = _A2AServerCallContextBuilder().build(request)
    assert context.state["headers"]["A2A-Version"] == "0.3"


def test_context_builder_defaults_pascal_case_method_to_v1():
    request = _jsonrpc_request(json_body={"method": "SendMessage"})
    context = _A2AServerCallContextBuilder().build(request)
    assert context.state["headers"]["A2A-Version"] == "1.0"


def test_context_builder_defaults_to_v1_when_json_body_is_missing():
    request = _jsonrpc_request()
    context = _A2AServerCallContextBuilder().build(request)
    assert context.state["headers"]["A2A-Version"] == "1.0"


@pytest.mark.asyncio
async def test_add_v0_3_compat_interface_appends_jsonrpc_binding():
    card = _agent_card(
        interfaces=[
            AgentInterface(
                protocol_binding="JSONRPC",
                protocol_version="1.0",
                url="https://example.test/a2a/app",
            )
        ]
    )
    updated = await _add_v0_3_compat_interface(card)
    versions = [iface.protocol_version for iface in updated.supported_interfaces]
    assert versions == ["1.0", "0.3"]
    compat = updated.supported_interfaces[1]
    assert compat.protocol_binding == "JSONRPC"
    assert compat.url == "https://example.test/a2a/app"


@pytest.mark.asyncio
async def test_add_v0_3_compat_interface_leaves_empty_card_unchanged():
    card = _agent_card()
    updated = await _add_v0_3_compat_interface(card)
    assert list(updated.supported_interfaces) == []


def test_default_capabilities_enable_streaming_and_adk_extension():
    capabilities = _default_capabilities()
    assert capabilities.streaming is True
    assert len(capabilities.extensions) == 1
    assert capabilities.extensions[0].uri.endswith("/a2a/a2a-extension/")
