"""Level 1 unit tests for backend.ai.feedback (temp store & SQLite, zero network)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from backend.ai.feedback import (
    format_few_shot_context,
    load_from_sqlite,
    record_decision,
    retrieve_few_shot,
    seed_from_json,
)
from contracts.schemas import FeedbackExample, VerificationStatus


SEED_PATH = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "feedback_seed.json"


def test_seed_record_persist_and_deduplicate(tmp_path):
    store = tmp_path / "feedback_store.json"
    seeded = seed_from_json(str(SEED_PATH), store_path=str(store))
    assert len(seeded) == 3
    assert store.exists()
    # No leftover atomic temp files
    assert list(tmp_path.glob("*.tmp")) == []

    ex = record_decision(
        "demobank-new.example",
        "Confirmed Fraud",
        narrative="DemoBank urgent KYC fee",
        claimed_brand="DemoBank",
        upi_ids=["demokyc@okexample"],
        domains=["demobank-new.example"],
        fraud_type="kyc_phishing",
        example_id="FB-TEST-1",
        store_path=str(store),
    )
    assert isinstance(ex, FeedbackExample)
    assert ex.decision == VerificationStatus.VERIFIED_FRAUD

    # Upsert same example_id must not create duplicates
    record_decision(
        "demobank-new.example",
        VerificationStatus.VERIFIED_FRAUD,
        narrative="Updated narrative",
        claimed_brand="DemoBank",
        upi_ids=["demokyc@okexample"],
        domains=["demobank-new.example"],
        example_id="FB-TEST-1",
        store_path=str(store),
    )
    raw = json.loads(store.read_text(encoding="utf-8"))
    assert len(raw) == 4

    # False Positive alias
    fp = record_decision(
        "safe-gov.example",
        "False Positive",
        domains=["safe-gov.example"],
        store_path=str(store),
    )
    assert fp.decision == VerificationStatus.FALSE_POSITIVE

    # needs_review excluded from default retrieval
    record_decision(
        "unclear.example",
        VerificationStatus.NEEDS_REVIEW,
        narrative="mystery unclear token xyzzy",
        domains=["unclear.example"],
        store_path=str(store),
    )
    hits = retrieve_few_shot(narrative="mystery unclear token xyzzy", domains=["unclear.example"], store_path=str(store))
    assert all(h["decision"] != "needs_review" and h["decision"] != VerificationStatus.NEEDS_REVIEW for h in hits)


def test_retrieve_few_shot_ranking_and_determinism(tmp_path):
    store = tmp_path / "feedback_store.json"
    seed_from_json(str(SEED_PATH), store_path=str(store))

    # Exact UPI match ranks first
    upi_hits = retrieve_few_shot(upi_ids=["demokyc@okexample"], store_path=str(store))
    assert len(upi_hits) >= 1
    assert upi_hits[0]["example_id"] == "FB-001"
    assert upi_hits[0]["score"] > 0
    assert upi_hits[0]["match_reasons"]

    # Brand match retrieves TNEB
    brand_hits = retrieve_few_shot(claimed_brand="TNEB", store_path=str(store))
    assert len(brand_hits) >= 1
    assert brand_hits[0]["example_id"] == "FB-003"

    # Favicon hash match retrieves FB-002
    fav_hits = retrieve_few_shot(favicon_hash="-987654321", store_path=str(store))
    assert len(fav_hits) >= 1
    assert fav_hits[0]["example_id"] == "FB-002"

    # Deterministic tie-breaking
    h1 = retrieve_few_shot(narrative="DemoBank KYC", store_path=str(store))
    h2 = retrieve_few_shot(narrative="DemoBank KYC", store_path=str(store))
    assert [h["example_id"] for h in h1] == [h["example_id"] for h in h2]

    # Context formatting respects max_chars and frames as reference context
    ctx = format_few_shot_context(upi_hits, max_chars=250)
    assert len(ctx) <= 250
    assert "reference" in ctx.lower() or "officer" in ctx.lower() or "not" in ctx.lower()


def test_empty_corrupted_malformed_store_and_huge_narrative(tmp_path):
    # Empty / nonexistent store
    empty = tmp_path / "missing.json"
    assert retrieve_few_shot(upi_ids=["a@b"], store_path=str(empty)) == []

    # Corrupted JSON file
    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{not valid json", encoding="utf-8")
    assert retrieve_few_shot(upi_ids=["a@b"], store_path=str(corrupt)) == []

    # Malformed entries mixed with valid entry and duplicate IDs
    mixed = tmp_path / "mixed.json"
    mixed.write_text(
        json.dumps(
            [
                {"bad": "record"},
                "not_even_a_dict",
                {
                    "example_id": "FB-DUP",
                    "target_id": "a.example",
                    "decision": "verified_fraud",
                    "label_text": "Confirmed Fraud",
                    "upi_ids": ["dup@ybl"],
                },
                {
                    "example_id": "FB-DUP",
                    "target_id": "a.example",
                    "decision": "verified_fraud",
                    "label_text": "Confirmed Fraud",
                    "upi_ids": ["dup@ybl"],
                },
            ]
        ),
        encoding="utf-8",
    )
    hits = retrieve_few_shot(upi_ids=["dup@ybl"], narrative="x " * 20000, store_path=str(mixed))
    assert len(hits) == 1
    assert hits[0]["example_id"] == "FB-DUP"


def test_read_only_sqlite_adapter(tmp_path):
    db_path = tmp_path / "patrol.db"
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE verifications (
            target_id TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            analyst_notes TEXT,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "INSERT INTO verifications VALUES (?, ?, ?, ?)",
        ("demokyc@okexample", "verified_fraud", "Confirmed by officer", "2026-12-01T10:00:00Z"),
    )
    conn.execute(
        "INSERT INTO verifications VALUES (?, ?, ?, ?)",
        ("library.example", "false_positive", "Civic site", "2026-12-02T10:00:00Z"),
    )
    conn.commit()
    conn.close()

    before_bytes = db_path.read_bytes()
    loaded = load_from_sqlite(str(db_path))
    after_bytes = db_path.read_bytes()
    assert before_bytes == after_bytes
    assert len(loaded) == 2
    assert {e.target_id for e in loaded} == {"demokyc@okexample", "library.example"}

    # Missing DB must return [] and must NOT create a file
    missing_db = tmp_path / "nope.db"
    assert load_from_sqlite(str(missing_db)) == []
    assert not missing_db.exists()

    # DB without verifications table must return [] without crash
    empty_db = tmp_path / "empty.db"
    sqlite3.connect(empty_db).close()
    assert load_from_sqlite(str(empty_db)) == []
