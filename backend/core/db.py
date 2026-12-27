import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.getenv("DB_PATH") or os.getenv("DATABASE_URL", "sqlite:///./data/patrol.db").replace("sqlite:///", ""))


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Create initial SQLite tables if they do not exist."""
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS complaints (
                id TEXT PRIMARY KEY,
                source TEXT NOT NULL,
                narrative TEXT NOT NULL,
                reported_at TEXT NOT NULL,
                amount_inr REAL
            );
            CREATE TABLE IF NOT EXISTS verifications (
                target_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                analyst_notes TEXT,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS blacklist (
                indicator_type TEXT NOT NULL,
                indicator_value TEXT NOT NULL,
                PRIMARY KEY (indicator_type, indicator_value)
            );
            CREATE TABLE IF NOT EXISTS monitored_targets (
                target_id TEXT PRIMARY KEY,
                url TEXT NOT NULL,
                last_ip TEXT,
                last_status INTEGER,
                last_upi_hash TEXT,
                last_blacklisted INTEGER DEFAULT 0,
                last_content_hash TEXT,
                last_checked_at TEXT
            );
            CREATE TABLE IF NOT EXISTS monitor_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                target_id TEXT NOT NULL,
                alert_type TEXT NOT NULL,
                details TEXT NOT NULL,
                detected_at TEXT NOT NULL
            );
            """
        )
