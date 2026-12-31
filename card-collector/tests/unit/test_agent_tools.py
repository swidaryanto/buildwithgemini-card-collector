"""Unit tests for the Card Collector agent tools."""

import json
import urllib.error
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.agent import (
    add_card,
    generate_card_artwork,
    get_card,
    list_cards,
    lookup_external_creature,
    open_booster_pack,
    update_card,
)


def test_list_cards():
    with patch("app.agent._get_firestore_client") as mock_client:
        mock_db = MagicMock()
        mock_client.return_value = mock_db
        mock_doc = MagicMock()
        mock_doc.id = "card_001"
        mock_doc.to_dict.return_value = {"name": "Ignis Drake", "element": "Fire"}
        mock_db.collection.return_value.limit.return_value.stream.return_value = [
            mock_doc
        ]

        result = list_cards(limit=1)
        assert len(result) == 1
        assert result[0]["name"] == "Ignis Drake"
        assert result[0]["id"] == "card_001"


def test_list_cards_empty_document():
    with patch("app.agent._get_firestore_client") as mock_client:
        mock_db = MagicMock()
        mock_client.return_value = mock_db
        empty_doc = MagicMock()
        empty_doc.id = "card_empty"
        empty_doc.to_dict.return_value = None
        filled_doc = MagicMock()
        filled_doc.id = "card_001"
        filled_doc.to_dict.return_value = {"name": "Ignis Drake", "element": "Fire"}
        mock_db.collection.return_value.limit.return_value.stream.return_value = [
            empty_doc,
            filled_doc,
        ]

        result = list_cards(limit=2)
        assert result == [
            {"id": "card_empty"},
            {"name": "Ignis Drake", "element": "Fire", "id": "card_001"},
        ]


def test_list_cards_filters_capitalize_element_and_rarity():
    with patch("app.agent._get_firestore_client") as mock_client:
        mock_db = MagicMock()
        mock_client.return_value = mock_db
        query = mock_db.collection.return_value
        query.where.return_value = query
        mock_doc = MagicMock()
        mock_doc.id = "card_001"
        mock_doc.to_dict.return_value = {
            "name": "Ignis Drake",
            "element": "Fire",
            "rarity": "Legendary",
        }
        query.limit.return_value.stream.return_value = [mock_doc]

        result = list_cards(element="fire", rarity="legendary", limit=5)

        query.where.assert_any_call("element", "==", "Fire")
        query.where.assert_any_call("rarity", "==", "Legendary")
        query.limit.assert_called_once_with(5)
        assert result[0]["id"] == "card_001"
        assert result[0]["name"] == "Ignis Drake"


def test_get_card():
    with patch("app.agent._get_firestore_client") as mock_client:
        mock_db = MagicMock()
        mock_client.return_value = mock_db
        mock_doc = MagicMock()
        mock_doc.exists = True
        mock_doc.id = "card_001"
        mock_doc.to_dict.return_value = {"name": "Ignis Drake", "element": "Fire"}
        mock_db.collection.return_value.document.return_value.get.return_value = (
            mock_doc
        )

        result = get_card("card_001")
        assert result["name"] == "Ignis Drake"
        assert result["id"] == "card_001"


def test_get_card_falls_back_to_case_insensitive_name():
    with patch("app.agent._get_firestore_client") as mock_client:
        mock_db = MagicMock()
        mock_client.return_value = mock_db
        missing = MagicMock()
        missing.exists = False
        mock_db.collection.return_value.document.return_value.get.return_value = missing

        other = MagicMock()
        other.id = "card_002"
        other.to_dict.return_value = {"name": "Aqua Siren", "element": "Water"}
        match = MagicMock()
        match.id = "card_001"
        match.to_dict.return_value = {"name": "Ignis Drake", "element": "Fire"}
        mock_db.collection.return_value.stream.return_value = [other, match]

        result = get_card("  ignis drake  ")
        assert result["id"] == "card_001"
        assert result["name"] == "Ignis Drake"


def test_get_card_not_found():
    with patch("app.agent._get_firestore_client") as mock_client:
        mock_db = MagicMock()
        mock_client.return_value = mock_db
        missing = MagicMock()
        missing.exists = False
        mock_db.collection.return_value.document.return_value.get.return_value = missing
        mock_db.collection.return_value.stream.return_value = []

        result = get_card("Unknown Beast")
        assert result == {"error": "Card 'Unknown Beast' not found in the catalog."}


def test_get_card_empty_document():
    with patch("app.agent._get_firestore_client") as mock_client:
        mock_db = MagicMock()
        mock_client.return_value = mock_db
        mock_doc = MagicMock()
        mock_doc.exists = True
        mock_doc.id = "card_empty"
        mock_doc.to_dict.return_value = None
        mock_db.collection.return_value.document.return_value.get.return_value = (
            mock_doc
        )

        result = get_card("card_empty")
        assert result == {"id": "card_empty"}


def test_add_card_writes_normalized_document():
    with patch("app.agent._get_firestore_client") as mock_client:
        mock_db = MagicMock()
        mock_client.return_value = mock_db
        mock_doc_ref = mock_db.collection.return_value.document.return_value

        result = add_card(
            name="Solar Phoenix",
            element="fire",
            rarity="legendary",
            hp=120,
            attack=90,
            defense=70,
            speed=110,
            ability="Solar Flare",
            description="A phoenix born from sunlight.",
            price=350,
        )

        mock_db.collection.assert_called_with("cards")
        mock_db.collection.return_value.document.assert_called_once_with(
            "card_solar_phoenix"
        )
        expected = {
            "id": "card_solar_phoenix",
            "name": "Solar Phoenix",
            "element": "Fire",
            "rarity": "Legendary",
            "hp": 120,
            "attack": 90,
            "defense": 70,
            "speed": 110,
            "ability": "Solar Flare",
            "description": "A phoenix born from sunlight.",
            "price": 350,
            "in_stock": True,
        }
        mock_doc_ref.set.assert_called_once_with(expected)
        assert result == {
            "status": "success",
            "message": "Card 'Solar Phoenix' added successfully.",
            "card": expected,
        }


def test_add_card_defaults_price_to_100():
    with patch("app.agent._get_firestore_client") as mock_client:
        mock_db = MagicMock()
        mock_client.return_value = mock_db

        result = add_card(
            name="Moss Sprite",
            element="Nature",
            rarity="Common",
            hp=40,
            attack=20,
            defense=25,
            speed=50,
            ability="Leaf Guard",
            description="A small forest spirit.",
        )

        written = mock_db.collection.return_value.document.return_value.set.call_args[0][
            0
        ]
        assert written["price"] == 100
        assert written["in_stock"] is True
        assert result["card"]["price"] == 100


def test_update_card_by_id():
    with patch("app.agent._get_firestore_client") as mock_client:
        mock_db = MagicMock()
        mock_client.return_value = mock_db
        mock_doc = MagicMock()
        mock_doc.exists = True
        mock_doc_ref = mock_db.collection.return_value.document.return_value
        mock_doc_ref.get.return_value = mock_doc

        result = update_card(
            "card_001", price=275, in_stock=False, ability="Inferno Dash"
        )

        mock_doc_ref.update.assert_called_once_with(
            {"price": 275, "in_stock": False, "ability": "Inferno Dash"}
        )
        assert result["status"] == "success"
        assert "card_001" in result["message"]


def test_update_card_by_name():
    with patch("app.agent._get_firestore_client") as mock_client:
        mock_db = MagicMock()
        mock_client.return_value = mock_db
        collection = mock_db.collection.return_value

        missing = MagicMock()
        missing.exists = False
        lookup_ref = MagicMock()
        lookup_ref.get.return_value = missing
        found_ref = MagicMock()

        def document_for(doc_id: str):
            if doc_id == "Ignis Drake":
                return lookup_ref
            if doc_id == "card_001":
                return found_ref
            raise AssertionError(f"unexpected document id: {doc_id}")

        collection.document.side_effect = document_for
        match = MagicMock()
        match.id = "card_001"
        match.to_dict.return_value = {"name": "Ignis Drake"}
        collection.stream.return_value = [match]

        result = update_card("Ignis Drake", price=250)

        found_ref.update.assert_called_once_with({"price": 250})
        lookup_ref.update.assert_not_called()
        assert result["status"] == "success"
        assert "card_001" in result["message"]


def test_update_card_not_found():
    with patch("app.agent._get_firestore_client") as mock_client:
        mock_db = MagicMock()
        mock_client.return_value = mock_db
        missing = MagicMock()
        missing.exists = False
        mock_db.collection.return_value.document.return_value.get.return_value = missing
        mock_db.collection.return_value.stream.return_value = []

        result = update_card("Missing Card", price=10)
        assert result == {"error": "Card 'Missing Card' not found for update."}
        mock_db.collection.return_value.document.return_value.update.assert_not_called()


def test_update_card_no_change_when_fields_omitted():
    with patch("app.agent._get_firestore_client") as mock_client:
        mock_db = MagicMock()
        mock_client.return_value = mock_db
        mock_doc = MagicMock()
        mock_doc.exists = True
        mock_doc_ref = mock_db.collection.return_value.document.return_value
        mock_doc_ref.get.return_value = mock_doc

        result = update_card("card_001")

        mock_doc_ref.update.assert_not_called()
        assert result == {
            "status": "no_change",
            "message": "No valid fields provided to update.",
        }


def test_open_booster_pack():
    with patch("app.agent._get_firestore_client") as mock_client:
        mock_db = MagicMock()
        mock_client.return_value = mock_db
        mock_doc1 = MagicMock()
        mock_doc1.id = "c1"
        mock_doc1.to_dict.return_value = {"name": "Ignis Drake", "element": "Fire"}
        mock_doc2 = MagicMock()
        mock_doc2.id = "c2"
        mock_doc2.to_dict.return_value = {"name": "Aqua Siren", "element": "Water"}
        mock_doc3 = MagicMock()
        mock_doc3.id = "c3"
        mock_doc3.to_dict.return_value = {"name": "Terra Golem", "element": "Earth"}
        mock_db.collection.return_value.stream.return_value = [
            mock_doc1,
            mock_doc2,
            mock_doc3,
        ]

        pack = open_booster_pack("premium")
        assert pack["status"] == "success"
        assert pack["cards_drawn_count"] == 3
        assert len(pack["cards"]) == 3


def test_open_booster_pack_empty_catalog():
    with patch("app.agent._get_firestore_client") as mock_client:
        mock_db = MagicMock()
        mock_client.return_value = mock_db
        mock_db.collection.return_value.stream.return_value = []

        result = open_booster_pack()
        assert result == {"error": "No cards found in the catalog to open a pack."}


def test_open_booster_pack_draws_available_cards_when_catalog_is_small():
    with patch("app.agent._get_firestore_client") as mock_client:
        mock_db = MagicMock()
        mock_client.return_value = mock_db
        mock_doc = MagicMock()
        mock_doc.id = "c1"
        mock_doc.to_dict.return_value = {"name": "Ignis Drake", "element": "Fire"}
        mock_db.collection.return_value.stream.return_value = [mock_doc]

        pack = open_booster_pack("standard")
        assert pack["status"] == "success"
        assert pack["cards_drawn_count"] == 1
        assert pack["cards"] == [
            {"name": "Ignis Drake", "element": "Fire", "id": "c1"}
        ]


def _pokeapi_payload() -> dict:
    return {
        "name": "pikachu",
        "id": 25,
        "types": [{"type": {"name": "electric"}}],
        "stats": [
            {"stat": {"name": "hp"}, "base_stat": 35},
            {"stat": {"name": "attack"}, "base_stat": 55},
            {"stat": {"name": "defense"}, "base_stat": 40},
            {"stat": {"name": "speed"}, "base_stat": 90},
            {"stat": {"name": "special-attack"}, "base_stat": 50},
            {"stat": {"name": "special-defense"}, "base_stat": 50},
        ],
        "abilities": [{"ability": {"name": "static"}}],
        "sprites": {
            "front_default": "https://example.com/pikachu-front.png",
            "other": {
                "official-artwork": {
                    "front_default": "https://example.com/pikachu-art.png"
                }
            },
        },
        "height": 4,
        "weight": 60,
    }


def test_lookup_external_creature():
    mock_resp = MagicMock()
    mock_resp.read.return_value = json.dumps(_pokeapi_payload()).encode()
    mock_resp.__enter__.return_value = mock_resp
    mock_resp.__exit__.return_value = False

    with patch("app.agent.urllib.request.urlopen", return_value=mock_resp) as urlopen:
        result = lookup_external_creature("Pikachu")

    request = urlopen.call_args[0][0]
    assert request.full_url == "https://pokeapi.co/api/v2/pokemon/pikachu"
    assert result["status"] == "success"
    assert result["name"] == "Pikachu"
    assert result["pokedex_id"] == 25
    assert result["elements"] == ["Electric"]
    assert result["hp"] == 35
    assert result["abilities"] == ["Static"]
    assert result["artwork_url"] == "https://example.com/pikachu-art.png"
    assert result["height_m"] == 0.4
    assert result["weight_kg"] == 6.0


def test_lookup_external_creature_not_found():
    error = urllib.error.HTTPError(
        url="https://pokeapi.co/api/v2/pokemon/missingno",
        code=404,
        msg="Not Found",
        hdrs=None,
        fp=None,
    )
    with patch("app.agent.urllib.request.urlopen", side_effect=error):
        result = lookup_external_creature("missingno")

    assert result == {
        "error": "Creature 'missingno' was not found in the public database."
    }


def test_lookup_external_creature_http_error():
    error = urllib.error.HTTPError(
        url="https://pokeapi.co/api/v2/pokemon/pikachu",
        code=503,
        msg="Service Unavailable",
        hdrs=None,
        fp=None,
    )
    with patch("app.agent.urllib.request.urlopen", side_effect=error):
        result = lookup_external_creature("pikachu")

    assert result == {"error": "HTTP error 503 while querying public API."}


@pytest.mark.asyncio
async def test_generate_card_artwork():
    with (
        patch("app.agent.GenAIClient") as mock_genai_cls,
        patch("app.agent.storage.Client") as mock_storage_cls,
    ):
        # Mock GenAI response
        mock_genai_client = MagicMock()
        mock_genai_cls.return_value = mock_genai_client
        mock_part = MagicMock()
        mock_part.inline_data.data = b"fake_image_bytes"
        mock_part.inline_data.mime_type = "image/jpeg"
        mock_candidate = MagicMock()
        mock_candidate.content.parts = [mock_part]
        mock_response = MagicMock()
        mock_response.candidates = [mock_candidate]
        mock_genai_client.models.generate_content.return_value = mock_response

        # Mock Storage Client
        mock_storage_client = MagicMock()
        mock_storage_cls.return_value = mock_storage_client
        mock_bucket = MagicMock()
        mock_storage_client.bucket.return_value = mock_bucket
        mock_blob = MagicMock()
        mock_bucket.blob.return_value = mock_blob

        # Mock ToolContext
        mock_tool_context = MagicMock()
        mock_tool_context.save_artifact = AsyncMock()

        result = await generate_card_artwork(
            "Solar Phoenix",
            "A majestic fire bird with glowing wings",
            mock_tool_context,
        )
        assert result["status"] == "success"
        assert result["card_name"] == "Solar Phoenix"
        assert (
            "https://storage.googleapis.com/snap-tcg-cards-b661fd/cards/solar_phoenix_"
            in result["public_url"]
        )
        assert result["artifact_saved"] is True
        mock_tool_context.save_artifact.assert_called_once()
        mock_blob.upload_from_string.assert_called_once()
