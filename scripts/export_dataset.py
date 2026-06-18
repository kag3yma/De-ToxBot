from __future__ import annotations

import csv
import sys
from pathlib import Path

from app.config import Settings
from app.database import Database


def main() -> int:
    settings = Settings.from_env()
    db = Database(settings)
    db.initialize()

    output = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("dataset_export.csv")
    rows = db.export_decisions()
    with output.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["text", "action", "toxicity_score", "reason", "rewritten_text", "created_at"],
        )
        writer.writeheader()
        writer.writerows(rows)
    print(f"Exported {len(rows)} rows to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
