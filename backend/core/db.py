import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.getenv("DB_PATH") or os.getenv("DATABASE_URL", "sqlite:///./data/patrol.db").replace("sqlite:///", ""))


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    """Create initial SQLite tables if they do not exist."""
    conn = get_connection()
    try:
        with conn:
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
            CREATE TABLE IF NOT EXISTS complaint_indicators (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                complaint_id TEXT NOT NULL,
                indicator_type TEXT NOT NULL,
                indicator_value TEXT NOT NULL,
                confidence REAL NOT NULL DEFAULT 1.0,
                source TEXT NOT NULL DEFAULT 'extractor',
                metadata_json TEXT NOT NULL DEFAULT '{}',
                UNIQUE (complaint_id, indicator_type, indicator_value),
                FOREIGN KEY (complaint_id) REFERENCES complaints(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS risk_assessments (
                complaint_id TEXT PRIMARY KEY,
                overall_risk REAL NOT NULL,
                payment_risk REAL NOT NULL,
                fraud_type TEXT NOT NULL,
                explanation TEXT NOT NULL DEFAULT '',
                red_flags_json TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'pending',
                assessed_at TEXT NOT NULL,
                FOREIGN KEY (complaint_id) REFERENCES complaints(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS domain_intel (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                complaint_id TEXT NOT NULL,
                domain TEXT NOT NULL,
                status TEXT NOT NULL,
                whois_age_days INTEGER,
                dns_a_json TEXT NOT NULL DEFAULT '[]',
                dns_aaaa_json TEXT NOT NULL DEFAULT '[]',
                dns_mx_json TEXT NOT NULL DEFAULT '[]',
                dns_ns_json TEXT NOT NULL DEFAULT '[]',
                asn TEXT,
                ssl_issuer TEXT,
                ssl_json TEXT NOT NULL DEFAULT '{}',
                errors_json TEXT NOT NULL DEFAULT '[]',
                provenance_json TEXT NOT NULL DEFAULT '{}',
                checked_at TEXT NOT NULL,
                UNIQUE (complaint_id, domain),
                FOREIGN KEY (complaint_id) REFERENCES complaints(id) ON DELETE CASCADE
            );
            """
        )
    finally:
        conn.close()
