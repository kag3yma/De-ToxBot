from __future__ import annotations

from app.config import Settings
from app.database import Database


settings = Settings.from_env()
db = Database(settings)
db.initialize()
print(f"Database initialized: {db.path}")
