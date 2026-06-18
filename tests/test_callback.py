from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_confirmation_returns_code(tmp_path):
    settings = Settings(
        vk_confirmation_code="confirm-code",
        vk_enabled=False,
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        banned_words_file="/not/exist.txt",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        response = client.post("/vk/callback", json={"type": "confirmation"})
    assert response.status_code == 200
    assert response.text == "confirm-code"


def test_message_new_returns_ok_and_writes_db(tmp_path):
    settings = Settings(
        vk_enabled=False,
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        banned_words=["редис"],
        banned_words_file="/not/exist.txt",
    )
    app = create_app(settings)
    event = {
        "type": "message_new",
        "event_id": "e1",
        "object": {
            "message": {
                "id": 1,
                "conversation_message_id": 1,
                "peer_id": 2000000001,
                "from_id": 123,
                "text": "Привет",
            }
        },
    }
    with TestClient(app) as client:
        response = client.post("/vk/callback", json=event)
        stats = client.get("/stats").json()
    assert response.status_code == 200
    assert response.text == "ok"
    assert stats["messages"] == 1
    assert stats["decisions"] == 1
