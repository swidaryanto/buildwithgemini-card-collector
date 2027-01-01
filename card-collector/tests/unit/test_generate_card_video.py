"""Unit tests for generate_card_video, with auth, HTTP, and GCS mocked."""

import base64
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.agent import (
    IMAGE_BUCKET_NAME,
    PROJECT_ID,
    VIDEO_LOCATION,
    VIDEO_MODEL,
    generate_card_video,
)

_VIDEO_BYTES = b"fake-mp4-bytes"
_VIDEO_B64 = base64.b64encode(_VIDEO_BYTES).decode()
_INTERACTIONS_URL = (
    f"https://aiplatform.googleapis.com/v1beta1/projects/{PROJECT_ID}"
    f"/locations/{VIDEO_LOCATION}/interactions"
)


def _video_response(
    *,
    mime_type: str | None = "video/mp4",
    extra_steps: list[dict] | None = None,
) -> dict:
    content: dict = {"type": "video", "data": _VIDEO_B64}
    if mime_type is not None:
        content["mime_type"] = mime_type
    steps = list(extra_steps or [])
    steps.append({"type": "model_output", "content": [content]})
    return {"steps": steps}


def _ok_http_response(payload: dict) -> MagicMock:
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = payload
    return resp


def _storage_mocks() -> tuple[MagicMock, MagicMock]:
    mock_storage_client = MagicMock()
    mock_bucket = MagicMock()
    mock_blob = MagicMock()
    mock_storage_client.bucket.return_value = mock_bucket
    mock_bucket.blob.return_value = mock_blob
    return mock_storage_client, mock_blob


@pytest.mark.asyncio
async def test_generate_card_video_uploads_decoded_bytes_and_saves_artifact():
    mock_session = MagicMock()
    mock_session.post.return_value = _ok_http_response(
        _video_response(
            extra_steps=[
                {"type": "tool_call", "content": [{"type": "text", "text": "skip"}]},
                {
                    "type": "model_output",
                    "content": [{"type": "text", "text": "not video"}],
                },
            ]
        )
    )
    mock_storage_client, mock_blob = _storage_mocks()
    mock_tool_context = MagicMock()
    mock_tool_context.save_artifact = AsyncMock()

    with (
        patch("app.agent.google.auth.default", return_value=(MagicMock(), PROJECT_ID)),
        patch("app.agent.AuthorizedSession", return_value=mock_session),
        patch("app.agent.storage.Client", return_value=mock_storage_client),
    ):
        result = await generate_card_video(
            "Solar Phoenix",
            "The phoenix dives through a ring of fire",
            mock_tool_context,
        )

    mock_session.post.assert_called_once()
    post_url = mock_session.post.call_args.args[0]
    post_kwargs = mock_session.post.call_args.kwargs
    assert post_url == _INTERACTIONS_URL
    assert post_kwargs["timeout"] == 180
    assert post_kwargs["json"]["model"] == VIDEO_MODEL
    assert "Solar Phoenix" in post_kwargs["json"]["input"][0]["text"]
    assert "ring of fire" in post_kwargs["json"]["input"][0]["text"]

    mock_storage_client.bucket.assert_called_once_with(IMAGE_BUCKET_NAME)
    blob_path = mock_storage_client.bucket.return_value.blob.call_args.args[0]
    assert blob_path.startswith("videos/solar_phoenix_")
    assert blob_path.endswith(".mp4")
    mock_blob.upload_from_string.assert_called_once_with(
        _VIDEO_BYTES, content_type="video/mp4"
    )
    mock_tool_context.save_artifact.assert_awaited_once()
    artifact_name, artifact_part = mock_tool_context.save_artifact.await_args.args
    assert artifact_name == "solar_phoenix.mp4"
    assert artifact_part.inline_data.data == _VIDEO_BYTES
    assert artifact_part.inline_data.mime_type == "video/mp4"

    assert result["status"] == "success"
    assert result["card_name"] == "Solar Phoenix"
    assert result["artifact_name"] == "solar_phoenix.mp4"
    assert result["artifact_saved"] is True
    assert result["public_url"] == (
        f"https://storage.googleapis.com/{IMAGE_BUCKET_NAME}/{blob_path}"
    )


@pytest.mark.asyncio
async def test_generate_card_video_defaults_mime_type_when_omitted():
    mock_session = MagicMock()
    mock_session.post.return_value = _ok_http_response(_video_response(mime_type=None))
    mock_storage_client, mock_blob = _storage_mocks()

    with (
        patch("app.agent.google.auth.default", return_value=(MagicMock(), PROJECT_ID)),
        patch("app.agent.AuthorizedSession", return_value=mock_session),
        patch("app.agent.storage.Client", return_value=mock_storage_client),
    ):
        result = await generate_card_video("Frost Wyrm", "Ice shards spiral outward")

    mock_blob.upload_from_string.assert_called_once_with(
        _VIDEO_BYTES, content_type="video/mp4"
    )
    assert result["status"] == "success"
    assert result["artifact_saved"] is False
    assert result["artifact_name"] == "frost_wyrm.mp4"


@pytest.mark.asyncio
async def test_generate_card_video_returns_api_error_status():
    mock_session = MagicMock()
    error_resp = MagicMock()
    error_resp.status_code = 429
    error_resp.text = "quota exceeded"
    mock_session.post.return_value = error_resp

    with (
        patch("app.agent.google.auth.default", return_value=(MagicMock(), PROJECT_ID)),
        patch("app.agent.AuthorizedSession", return_value=mock_session),
        patch("app.agent.storage.Client") as mock_storage_cls,
    ):
        result = await generate_card_video("Solar Phoenix", "A short idle loop")

    assert result == {"error": "Interactions API returned status 429: quota exceeded"}
    mock_storage_cls.assert_not_called()


@pytest.mark.asyncio
async def test_generate_card_video_returns_error_when_response_has_no_video():
    mock_session = MagicMock()
    mock_session.post.return_value = _ok_http_response(
        {
            "steps": [
                {
                    "type": "model_output",
                    "content": [{"type": "video", "mime_type": "video/mp4"}],
                }
            ]
        }
    )

    with (
        patch("app.agent.google.auth.default", return_value=(MagicMock(), PROJECT_ID)),
        patch("app.agent.AuthorizedSession", return_value=mock_session),
        patch("app.agent.storage.Client") as mock_storage_cls,
    ):
        result = await generate_card_video("Solar Phoenix", "A short idle loop")

    assert result == {"error": "No video data found in the model response."}
    mock_storage_cls.assert_not_called()


@pytest.mark.asyncio
async def test_generate_card_video_still_uploads_when_artifact_save_fails():
    mock_session = MagicMock()
    mock_session.post.return_value = _ok_http_response(_video_response())
    mock_storage_client, mock_blob = _storage_mocks()
    mock_tool_context = MagicMock()
    mock_tool_context.save_artifact = AsyncMock(
        side_effect=RuntimeError("no artifact store")
    )

    with (
        patch("app.agent.google.auth.default", return_value=(MagicMock(), PROJECT_ID)),
        patch("app.agent.AuthorizedSession", return_value=mock_session),
        patch("app.agent.storage.Client", return_value=mock_storage_client),
    ):
        result = await generate_card_video(
            "Solar Phoenix",
            "A short idle loop",
            mock_tool_context,
        )

    mock_blob.upload_from_string.assert_called_once()
    assert result["status"] == "success"
    assert result["artifact_saved"] is False


@pytest.mark.asyncio
async def test_generate_card_video_wraps_auth_failures():
    with patch(
        "app.agent.google.auth.default",
        side_effect=RuntimeError("credentials missing"),
    ):
        result = await generate_card_video("Solar Phoenix", "A short idle loop")

    assert result == {"error": "Failed to generate card video: credentials missing"}
