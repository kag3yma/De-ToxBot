from app.config import Settings
from app.moderation_service import ModerationService


def make_service() -> ModerationService:
    settings = Settings(
        banned_words=["редис", "дурак"],
        banned_words_file="/not/exist.txt",
        ml_classifier_enabled=False,
        rewrite_threshold=0.55,
        block_threshold=0.85,
    )
    return ModerationService(settings)


def test_neutral_message_is_allowed():
    service = make_service()
    result = service.moderate("Привет, как дела?")
    assert result.action == "allow"
    assert result.toxicity_score == 0.0


def test_banned_word_is_blocked():
    service = make_service()
    result = service.moderate("Ты редис")
    assert result.action == "block"
    assert "редис" in result.matched_terms


def test_aggressive_message_goes_to_rewrite_or_block():
    service = make_service()
    result = service.moderate("Заткнись!!")
    assert result.action in {"rewrite", "block"}
    assert result.toxicity_score >= 0.55
