"""Unit tests for A2UI parsing, sanitizing, and renderability helpers."""

import json

from google.adk.models.llm_response import LlmResponse
from google.genai import types

from app.a2ui_utils import (
    _FALLBACK_TEXT,
    _IMAGE_NOTE,
    _extract_a2ui_messages,
    _iter_json_values,
    _sanitize_image_components,
    _surface_is_renderable,
    a2ui_callback,
)


def _llm_response(text: str) -> LlmResponse:
    return LlmResponse(
        content=types.Content(role="model", parts=[types.Part(text=text)])
    )


def _renderable_surface() -> list[dict]:
    return [
        {"beginRendering": {"surfaceId": "s", "root": "card"}},
        {
            "surfaceUpdate": {
                "surfaceId": "s",
                "components": [
                    {"id": "card", "component": {"Card": {"child": "title"}}},
                    {
                        "id": "title",
                        "component": {
                            "Text": {"text": {"literalString": "Ignis Drake"}}
                        },
                    },
                ],
            }
        },
    ]


def test_iter_json_values_skips_junk_between_objects():
    values = list(_iter_json_values('noise {"a": 1} , [2, 3] trailing'))
    assert values == [{"a": 1}, [2, 3]]


def test_iter_json_values_keeps_valid_prefix_before_malformed_json():
    values = list(_iter_json_values('{"ok": true}{"broken": '))
    assert values == [{"ok": True}]


def test_extract_a2ui_messages_from_fenced_array():
    payload = "```json\n" + json.dumps(_renderable_surface()) + "\n```"
    messages = _extract_a2ui_messages(payload)
    assert [next(iter(message)) for message in messages] == [
        "beginRendering",
        "surfaceUpdate",
    ]
    assert messages[0]["beginRendering"]["root"] == "card"


def test_extract_a2ui_messages_from_concatenated_objects_and_tags():
    begin = {"beginRendering": {"surfaceId": "s", "root": "title"}}
    update = {
        "surfaceUpdate": {
            "surfaceId": "s",
            "components": [
                {
                    "id": "title",
                    "component": {"Text": {"text": {"literalString": "Hi"}}},
                }
            ],
        }
    }
    payload = "<a2ui-json>" + json.dumps(begin) + json.dumps(update) + "</a2ui-json>"
    messages = _extract_a2ui_messages(payload)
    assert messages == [begin, update]


def test_extract_a2ui_messages_unwraps_data_envelope():
    inner = {"beginRendering": {"surfaceId": "s", "root": "title"}}
    payload = json.dumps({"kind": "data", "data": inner})
    assert _extract_a2ui_messages(payload) == [inner]


def test_sanitize_image_components_replaces_non_http_urls():
    messages = [
        {
            "surfaceUpdate": {
                "components": [
                    {
                        "id": "art",
                        "component": {
                            "Image": {"url": {"literalString": "solar_phoenix.jpg"}}
                        },
                    }
                ]
            }
        }
    ]
    _sanitize_image_components(messages)
    component = messages[0]["surfaceUpdate"]["components"][0]
    assert component["id"] == "art"
    assert component["component"]["Text"]["text"]["literalString"] == _IMAGE_NOTE


def test_sanitize_image_components_keeps_https_urls():
    image = {
        "id": "art",
        "component": {
            "Image": {
                "url": {
                    "literalString": "https://storage.googleapis.com/bucket/card.jpg"
                }
            }
        },
    }
    messages = [{"surfaceUpdate": {"components": [image]}}]
    _sanitize_image_components(messages)
    assert messages[0]["surfaceUpdate"]["components"][0]["component"]["Image"]


def test_surface_is_renderable_requires_body_and_resolved_refs():
    assert _surface_is_renderable(_renderable_surface()) is True
    assert (
        _surface_is_renderable([{"beginRendering": {"surfaceId": "s", "root": "card"}}])
        is False
    )
    dangling = _renderable_surface()
    dangling[0]["beginRendering"]["root"] = "missing"
    assert _surface_is_renderable(dangling) is False


def test_surface_is_renderable_accepts_data_model_update():
    assert _surface_is_renderable([{"dataModelUpdate": {"surfaceId": "s"}}]) is True


def test_a2ui_callback_leaves_plain_text_unchanged():
    assert a2ui_callback(None, _llm_response("Here are three Fire cards.")) is None


def test_a2ui_callback_wraps_renderable_surface():
    result = a2ui_callback(None, _llm_response(json.dumps(_renderable_surface())))
    assert result is not None
    assert result.custom_metadata == {"a2a:response": "true"}
    assert len(result.content.parts) == 2
    blob = result.content.parts[0].inline_data
    assert blob.mime_type == "text/plain"
    assert blob.data.startswith(b"<a2a_datapart_json>")
    assert blob.data.endswith(b"</a2a_datapart_json>")
    wrapped = json.loads(
        blob.data[len(b"<a2a_datapart_json>") : -len(b"</a2a_datapart_json>")]
    )
    assert wrapped["kind"] == "data"
    assert wrapped["metadata"]["mimeType"] == "application/json+a2ui"
    assert "beginRendering" in wrapped["data"]


def test_a2ui_callback_falls_back_when_surface_is_unrenderable():
    result = a2ui_callback(
        None,
        _llm_response('{"beginRendering": {"surfaceId": "s", "root": "card"}}'),
    )
    assert result is not None
    assert result.content.parts[0].text == _FALLBACK_TEXT
