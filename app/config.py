from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _load_env_file(path: Path) -> None:
    """Lightweight .env loader without mandatory external dependency."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def _bool(value: str | bool | None, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return value.strip().lower() in {"1", "true", "yes", "y", "on", "да"}


def _float(value: str | float | int | None, default: float) -> float:
    if value is None or value == "":
        return default
    return float(value)


def _int(value: str | int | None, default: int = 0) -> int:
    if value is None or value == "":
        return default
    return int(value)


def _csv_ints(value: str | Iterable[int] | None) -> set[int]:
    if value is None:
        return set()
    if not isinstance(value, str):
        return {int(x) for x in value}
    result: set[int] = set()
    for part in value.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            result.add(int(part))
        except ValueError:
            continue
    return result


def _csv_strings(value: str | Iterable[str] | None) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, str):
        return [str(x).strip() for x in value if str(x).strip()]
    result: list[str] = []
    for part in value.replace(";", ",").split(","):
        part = part.strip()
        if part:
            result.append(part)
    return result


@dataclass(slots=True)
class Settings:
    app_name: str = "DeTox Bot"
    environment: str = "dev"
    log_level: str = "INFO"

    vk_confirmation_code: str = ""
    vk_group_token: str = ""
    vk_group_id: int = 0
    vk_api_version: str = "5.199"
    vk_api_url: str = "https://api.vk.com/method/"
    vk_enabled: bool = True
    send_warnings: bool = True

    allowed_user_ids: set[int] = field(default_factory=set)
    admin_role_name: str = "admin"

    database_url: str = "sqlite:///detox_bot.db"
    skip_duplicate_events: bool = True

    toxicity_threshold: float = 0.55
    rewrite_threshold: float = 0.55
    block_threshold: float = 0.85
    rule_block_enabled: bool = True

    banned_words: list[str] = field(default_factory=list)
    banned_words_file: str = str(PROJECT_ROOT / "data" / "banned_words.txt")

    ml_classifier_enabled: bool = False
    ml_classifier_model: str = "cointegrated/rubert-tiny-toxicity"
    ml_rewrite_enabled: bool = False
    ml_rewrite_model: str = "s-nlp/ruT5-base-detox"
    ml_device: int = -1

    rewrite_fallback_action: str = "block"
    min_rewrite_len: int = 6
    max_rewrite_len: int = 256

    @classmethod
    def from_env(cls, env_file: str | Path | None = None) -> "Settings":
        if env_file is None:
            env_file = PROJECT_ROOT / ".env"
        _load_env_file(Path(env_file))

        return cls(
            app_name=os.getenv("APP_NAME", "DeTox Bot"),
            environment=os.getenv("ENVIRONMENT", "dev"),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
            vk_confirmation_code=os.getenv("VK_CONFIRMATION_CODE", ""),
            vk_group_token=os.getenv("VK_GROUP_TOKEN", ""),
            vk_group_id=_int(os.getenv("VK_GROUP_ID"), 0),
            vk_api_version=os.getenv("VK_API_VERSION", "5.199"),
            vk_api_url=os.getenv("VK_API_URL", "https://api.vk.com/method/"),
            vk_enabled=_bool(os.getenv("VK_ENABLED"), True),
            send_warnings=_bool(os.getenv("SEND_WARNINGS"), True),
            allowed_user_ids=_csv_ints(os.getenv("ALLOWED_USER_IDS")),
            admin_role_name=os.getenv("ADMIN_ROLE_NAME", "admin"),
            database_url=os.getenv("DATABASE_URL", "sqlite:///detox_bot.db"),
            skip_duplicate_events=_bool(os.getenv("SKIP_DUPLICATE_EVENTS"), True),
            toxicity_threshold=_float(os.getenv("TOXICITY_THRESHOLD"), 0.55),
            rewrite_threshold=_float(os.getenv("REWRITE_THRESHOLD"), 0.55),
            block_threshold=_float(os.getenv("BLOCK_THRESHOLD"), 0.85),
            rule_block_enabled=_bool(os.getenv("RULE_BLOCK_ENABLED"), True),
            banned_words=_csv_strings(os.getenv("BANNED_WORDS")),
            banned_words_file=os.getenv("BANNED_WORDS_FILE", str(PROJECT_ROOT / "data" / "banned_words.txt")),
            ml_classifier_enabled=_bool(os.getenv("ML_CLASSIFIER_ENABLED"), False),
            ml_classifier_model=os.getenv("ML_CLASSIFIER_MODEL", "cointegrated/rubert-tiny-toxicity"),
            ml_rewrite_enabled=_bool(os.getenv("ML_REWRITE_ENABLED"), False),
            ml_rewrite_model=os.getenv("ML_REWRITE_MODEL", "s-nlp/ruT5-base-detox"),
            ml_device=_int(os.getenv("ML_DEVICE"), -1),
            rewrite_fallback_action=os.getenv("REWRITE_FALLBACK_ACTION", "block"),
            min_rewrite_len=_int(os.getenv("MIN_REWRITE_LEN"), 6),
            max_rewrite_len=_int(os.getenv("MAX_REWRITE_LEN"), 256),
        )

    def database_path(self) -> Path:
        if not self.database_url.startswith("sqlite:///"):
            raise ValueError("This MVP implementation supports DATABASE_URL only in sqlite:///path format")
        raw_path = self.database_url.replace("sqlite:///", "", 1)
        path = Path(raw_path)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        return path
