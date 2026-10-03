from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from therapai.api.app import create_app
from therapai.application.service import TherapAIService
from therapai.persistence.sqlite import SQLiteRepository
from therapai.providers.chat import DeterministicWellbeingResponder
from therapai.security.encryption import TextCipher


def test_api_check_in_chat_export_and_delete(tmp_path: Path) -> None:
    repository = SQLiteRepository(tmp_path / "history.sqlite3", TextCipher.for_testing())
    service = TherapAIService(repository, DeterministicWellbeingResponder())
    client = TestClient(create_app(service))

    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/v1/product").json()["minimum_age"] == 18

    check_in = client.post(
        "/v1/check-ins", json={"mood": 3, "energy": 2, "stress": 4, "note": "Long day"}
    )
    assert check_in.status_code == 201

    conversation = client.post("/v1/conversations", json={"title": "Today"})
    assert conversation.status_code == 201
    conversation_id = conversation.json()["id"]

    reply = client.post(
        f"/v1/conversations/{conversation_id}/messages",
        json={"content": "I feel stressed"},
    )
    assert reply.status_code == 200
    assert reply.json()["safety_routed"] is False

    exported = client.get("/v1/privacy/export")
    assert exported.status_code == 200
    assert exported.json()["check_ins"][0]["note"] == "Long day"
    assert len(exported.json()["conversations"][0]["messages"]) == 2

    deleted = client.delete("/v1/privacy/all")
    assert deleted.status_code == 204
    assert client.get("/v1/check-ins").json() == []
    repository.close()


def test_api_requires_configured_bearer_token(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("THERAPAI_API_TOKEN", "test-token")
    repository = SQLiteRepository(tmp_path / "history.sqlite3", TextCipher.for_testing())
    service = TherapAIService(repository, DeterministicWellbeingResponder())
    client = TestClient(create_app(service))

    assert client.get("/v1/product").status_code == 401
    assert (
        client.get("/v1/product", headers={"Authorization": "Bearer test-token"}).status_code == 200
    )
    repository.close()
