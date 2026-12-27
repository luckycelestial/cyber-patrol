"""Seed local SQLite database with ~50 synthetic NCRP complaints, blacklist entries, and monitor targets."""

import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.core.db import get_connection, init_db

ROOT = Path(__file__).resolve().parents[1]


def seed() -> None:
    init_db()
    complaints_csv = ROOT / "data" / "seed" / "sample_ncrp_complaints.csv"
    legacy_csv = ROOT / "data" / "seed" / "sample_ncrp.csv"
    blacklist_path = ROOT / "data" / "seed" / "mock_blacklist.json"

    inserted_ids = set()

    with get_connection() as conn:
        for csv_path in (complaints_csv, legacy_csv):
            if csv_path.exists():
                with csv_path.open(encoding="utf-8") as f:
                    for row in csv.DictReader(f):
                        cid = row["complaint_id"]
                        inserted_ids.add(cid)
                        conn.execute(
                            """
                            INSERT OR IGNORE INTO complaints (id, source, narrative, reported_at, amount_inr)
                            VALUES (?, ?, ?, ?, ?)
                            """,
                            (
                                cid,
                                row["source"],
                                row["narrative"],
                                row["reported_at"],
                                float(row["amount_inr"]) if row.get("amount_inr") else None,
                            ),
                        )

        # Top up to ~50 realistic historical NCRP records for clustering & trend demos
        base_time = datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc)
        templates = [
            ("NCRP", "https://sbi-kyc-update.xyz", "rahulkumar98@ybl", 25000, "Historical KYC phishing complaint linked to sbi-kyc-update.xyz."),
            ("NCRP", "https://vip-crypto-doubler.vip", "rahulkumar98@ybl", 54000, "Historical crypto doubling fraud via @vip_trade_desk."),
            ("1930-Helpline", "https://hdfc-netbannking-verify.in", "hdfc.helpdesk@ybl", 38000, "1930 helpline report for fake HDFC netbanking OTP page."),
            ("NCRP", "https://fast-loan-approval-demo.xyz", "instantloan@ybl", 12000, "Fake instant loan processing fee demand."),
            ("NCRP", "https://indiapost-parcel-duty.in", "customs.clear@paytm", 3200, "Fake parcel customs fee SMS."),
        ]
        for idx in range(1, 42):
            cid = f"NCRP-2026-HIST-{idx:03d}"
            if cid in inserted_ids:
                continue
            src, url, upi, amt, desc = templates[idx % len(templates)]
            ts = (base_time + timedelta(days=idx)).isoformat()
            conn.execute(
                """
                INSERT OR IGNORE INTO complaints (id, source, narrative, reported_at, amount_inr)
                VALUES (?, ?, ?, ?, ?)
                """,
                (cid, src, f"{desc} Ref #{idx} ({url}, UPI: {upi}).", ts, float(amt + idx * 250)),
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

        # Ensure demo syndicate blacklist indicators are also present
        for ind_type, ind_val in (
            ("domain", "sbi-kyc-update.xyz"),
            ("domain", "vip-crypto-doubler.vip"),
            ("domain", "instant-usdt-bonus.vip"),
            ("upi_id", "rahulkumar98@ybl"),
            ("upi_id", "sbikyc.verify@okaxis"),
        ):
            conn.execute(
                "INSERT OR IGNORE INTO blacklist (indicator_type, indicator_value) VALUES (?, ?)",
                (ind_type, ind_val),
            )

        # Seed initial monitored targets for APScheduler periodic re-scan
        now_iso = datetime.now(timezone.utc).isoformat()
        monitored_seed = [
            ("sbi-kyc-update.xyz", "https://sbi-kyc-update.xyz"),
            ("hdfc-netbannking-verify.in", "https://hdfc-netbannking-verify.in"),
            ("zerodha-pro-returns.top", "https://zerodha-pro-returns.top"),
            ("quick-rewards-blog.online", "https://quick-rewards-blog.online"),
            ("vip-crypto-doubler.vip", "https://vip-crypto-doubler.vip"),
        ]
        for tid, turl in monitored_seed:
            conn.execute(
                """
                INSERT OR IGNORE INTO monitored_targets (target_id, url, last_checked_at)
                VALUES (?, ?, ?)
                """,
                (tid, turl, now_iso),
            )

    print("Seeded SQLite database at data/patrol.db")


if __name__ == "__main__":
    seed()
