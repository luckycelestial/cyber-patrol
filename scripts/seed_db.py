import csv
import json
from pathlib import Path
from backend.core.db import get_connection, init_db

ROOT = Path(__file__).resolve().parents[1]


def seed() -> None:
    init_db()
    csv_path = ROOT / "data" / "seed" / "sample_ncrp.csv"
    blacklist_path = ROOT / "data" / "seed" / "mock_blacklist.json"

    with get_connection() as conn:
        if csv_path.exists():
            with csv_path.open(encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO complaints (id, source, narrative, reported_at, amount_inr)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            row["complaint_id"],
                            row["source"],
                            row["narrative"],
                            row["reported_at"],
                            float(row["amount_inr"]) if row.get("amount_inr") else None,
                        ),
                    )
        if blacklist_path.exists():
            bl = json.loads(blacklist_path.read_text(encoding="utf-8"))
            for domain in bl.get("domains", []):
                conn.execute(
                    "INSERT OR IGNORE INTO blacklist (indicator_type, indicator_value) VALUES (?, ?)",
                    ("domain", domain),
                )
            for upi in bl.get("upi_ids", []):
                conn.execute(
                    "INSERT OR IGNORE INTO blacklist (indicator_type, indicator_value) VALUES (?, ?)",
                    ("upi_id", upi),
                )
            for phone in bl.get("phones", []):
                conn.execute(
                    "INSERT OR IGNORE INTO blacklist (indicator_type, indicator_value) VALUES (?, ?)",
                    ("phone", phone),
                )
    print("Seeded SQLite database at data/patrol.db")


if __name__ == "__main__":
    seed()
