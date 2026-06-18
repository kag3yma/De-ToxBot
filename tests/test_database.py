from app.config import Settings
from app.database import Database


def test_database_insert_and_stats(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'test.db'}")
    db = Database(settings)
    db.initialize()
    row_id = db.insert_message(
        peer_id=2000000001,
        user_id=123,
        text="test",
        vk_message_id=1,
        conversation_message_id=1,
        raw_event={"type": "message_new"},
    )
    db.insert_decision(
        message_row_id=row_id,
        peer_id=2000000001,
        user_id=123,
        action="allow",
        toxicity_score=0.0,
        reason="no_violation",
    )
    stats = db.stats()
    assert stats["messages"] == 1
    assert stats["decisions"] == 1
