"""M5: Officer Feedback Storage & Deterministic Few-Shot Retrieval.

Implements Section 5 feedback learning via **retrieval only** — NO fine-tuning,
NO embedding models, NO GPU usage, and ZERO network calls.

IMPORTANT SAFETY / EVIDENTIARY NOTE:
    Retrieved examples are **officer-labelled reference context only** and must
    NEVER be treated as ground-truth proof of fraud or innocence on a new case.
    Downstream AI modules (M1/M2) should record ``few_shot_example_ids`` for
    auditability and always present outputs as recommendations for officer review.

Storage:
    - Default JSON store: ``cyber-patrol/data/evidence/feedback_store.json``
      (gitignored). Override via the ``store_path`` argument or the
      ``FEEDBACK_STORE_PATH`` environment variable.
    - Writes are atomic (temporary file in the target directory + ``fsync`` +
      ``os.replace``) with deterministic upsert by ``example_id`` or normalised
      ``(target_id, decision)``.
    - Read-only SQLite adapter (``load_from_sqlite``) reads Member 2's
      ``verifications`` table via ``file:...?mode=ro`` URI without modifying
      ``backend/core/db.py`` or creating/mutating any database file.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import re
import sqlite3
import tempfile
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union
from urllib.parse import urlsplit

from pydantic import ValidationError
from rapidfuzz import fuzz

from contracts.schemas import (
    FeedbackExample,
    Indicator,
    IndicatorType,
    TaxonomyAnswer,
    VerificationStatus,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Paths, environment keys, and deterministic limits/weights
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STORE_PATH = REPO_ROOT / "data" / "evidence" / "feedback_store.json"
FEEDBACK_STORE_ENV = "FEEDBACK_STORE_PATH"

MAX_STORED_NARRATIVE_CHARS = 20_000
MAX_SCORING_NARRATIVE_CHARS = 4_000
MAX_CONTEXT_NARRATIVE_CHARS = 280

# Strictly hierarchical deterministic weights:
#   exact UPI (200) > exact favicon (100) + domain (50) + brand (20) + narr (10) = 180
#   exact favicon (100) > exact domain (50) + brand (20) + narr (10) = 80
#   exact domain (50) > subdomain (35) > fuzzy domain (25)
#   exact domain (50) > exact brand (20) + narr (10) = 30
#   exact brand (20) > fuzzy brand (14) & narrative (10)
SCORE_WEIGHTS: Dict[str, float] = {
    "upi_exact": 200.0,
    "upi_extra_per_match": 5.0,
    "upi_extra_cap": 10.0,
    "favicon_exact": 100.0,
    "domain_exact": 50.0,
    "domain_subdomain": 35.0,
    "domain_fuzzy_max": 25.0,
    "brand_exact": 20.0,
    "brand_fuzzy_max": 14.0,
    "narrative_token_max": 10.0,
}

FUZZY_DOMAIN_MIN_SIM = 72.0
FUZZY_BRAND_MIN_SIM = 80.0
NARRATIVE_MIN_SIM = 45.0

DEFAULT_RETRIEVAL_STATUSES: Tuple[VerificationStatus, ...] = (
    VerificationStatus.VERIFIED_FRAUD,
    VerificationStatus.FALSE_POSITIVE,
)

REFERENCE_CONTEXT_HEADER = (
    "Officer-labelled reference examples (context only; NOT ground-truth proof):"
)

CANONICAL_LABELS: Dict[VerificationStatus, str] = {
    VerificationStatus.VERIFIED_FRAUD: "Confirmed Fraud",
    VerificationStatus.FALSE_POSITIVE: "False Positive",
    VerificationStatus.NEEDS_REVIEW: "Needs Review",
    VerificationStatus.PENDING: "Pending Review",
}

_DECISION_ALIASES: Dict[str, VerificationStatus] = {
    "verified_fraud": VerificationStatus.VERIFIED_FRAUD,
    "verified fraud": VerificationStatus.VERIFIED_FRAUD,
    "confirmed_fraud": VerificationStatus.VERIFIED_FRAUD,
    "confirmed fraud": VerificationStatus.VERIFIED_FRAUD,
    "fraud": VerificationStatus.VERIFIED_FRAUD,
    "true_positive": VerificationStatus.VERIFIED_FRAUD,
    "true positive": VerificationStatus.VERIFIED_FRAUD,
    "false_positive": VerificationStatus.FALSE_POSITIVE,
    "false positive": VerificationStatus.FALSE_POSITIVE,
    "benign": VerificationStatus.FALSE_POSITIVE,
    "legitimate": VerificationStatus.FALSE_POSITIVE,
    "not_fraud": VerificationStatus.FALSE_POSITIVE,
    "not fraud": VerificationStatus.FALSE_POSITIVE,
    "needs_review": VerificationStatus.NEEDS_REVIEW,
    "needs review": VerificationStatus.NEEDS_REVIEW,
    "review": VerificationStatus.NEEDS_REVIEW,
    "uncertain": VerificationStatus.NEEDS_REVIEW,
    "pending": VerificationStatus.PENDING,
    "pending_review": VerificationStatus.PENDING,
    "pending review": VerificationStatus.PENDING,
}

_DEFANG_DOT_RE = re.compile(r"\s*(?:\[\.\]|\(\.\)|\[dot\]|\(dot\))\s*", re.IGNORECASE)
_DEFANG_SCHEME_RE = re.compile(r"^hxxp(s?)://", re.IGNORECASE)
_WHITESPACE_RE = re.compile(r"\s+")
_UTC_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_MULTIPART_SUFFIXES = frozenset(
    {
        "co.in",
        "gov.in",
        "org.in",
        "net.in",
        "ac.in",
        "edu.in",
        "nic.in",
        "res.in",
        "mil.in",
        "gen.in",
        "ind.in",
        "co.uk",
        "org.uk",
        "gov.uk",
        "ac.uk",
        "com.au",
        "net.au",
        "org.au",
        "gov.au",
        "co.jp",
        "com.sg",
        "co.nz",
    }
)


# ---------------------------------------------------------------------------
# Normalisation helpers
# ---------------------------------------------------------------------------


def resolve_store_path(store_path: Optional[Union[str, Path]] = None) -> Path:
    """Resolve the active feedback JSON store path dynamically."""
    if store_path is not None and str(store_path).strip():
        return Path(store_path)
    env_path = os.getenv(FEEDBACK_STORE_ENV, "").strip()
    if env_path:
        return Path(env_path)
    return DEFAULT_STORE_PATH


def normalize_decision(
    decision: Union[VerificationStatus, str],
) -> Tuple[VerificationStatus, str]:
    """Map an officer decision alias or enum to ``(VerificationStatus, label_text)``.

    Raises ``ValueError`` for unrecognised decision labels.
    """
    if isinstance(decision, VerificationStatus):
        return decision, CANONICAL_LABELS[decision]
    if not isinstance(decision, str):
        raise ValueError(
            f"Unsupported decision type {type(decision).__name__}; expected "
            "VerificationStatus or string alias."
        )
    cleaned = _WHITESPACE_RE.sub(" ", decision.strip().lower().replace("-", "_"))
    status = _DECISION_ALIASES.get(cleaned)
    if status is None:
        cleaned_spaces = cleaned.replace("_", " ")
        status = _DECISION_ALIASES.get(cleaned_spaces)
    if status is None:
        valid = ", ".join(sorted({"Confirmed Fraud", "False Positive", "Needs Review", "Pending"}))
        raise ValueError(
            f"Unrecognised decision {decision!r}. Expected one of: {valid} "
            "(or VerificationStatus enum values)."
        )
    return status, CANONICAL_LABELS[status]


def _normalise_upi(value: str) -> str:
    return value.strip().lower().replace("[@]", "@").replace("(@)", "@")


def _normalise_favicon(value: Optional[str]) -> Optional[str]:
    if not isinstance(value, str):
        return None
    cleaned = value.strip().lower()
    return cleaned or None


def _normalise_domain(value: str) -> str:
    raw = _DEFANG_DOT_RE.sub(".", value.strip().lower())
    raw = _DEFANG_SCHEME_RE.sub(lambda m: f"http{m.group(1)}://", raw)
    try:
        if "://" in raw:
            parsed = urlsplit(raw)
            host = parsed.hostname or ""
        else:
            parsed = urlsplit(f"//{raw}")
            host = parsed.hostname or raw.split("/", 1)[0].split(":", 1)[0]
    except ValueError:
        host = raw.split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0]
    host = host.strip().strip(".")
    if host.startswith("www."):
        host = host[4:]
    return host


def _domain_stem(normalised_domain: str) -> str:
    """Strip final TLD (or common multi-part suffix like ``.co.in``) for fuzzy matching."""
    parts = [p for p in normalised_domain.split(".") if p]
    if len(parts) >= 3 and ".".join(parts[-2:]) in _MULTIPART_SUFFIXES:
        return ".".join(parts[:-2])
    if len(parts) >= 2:
        return ".".join(parts[:-1])
    return normalised_domain


def _normalise_brand(value: Optional[str]) -> str:
    if not isinstance(value, str):
        return ""
    # Preserve Unicode letters (L*), combining marks (M*, required for Tamil),
    # and numerals (N*); replace punctuation/symbols with spaces.
    kept = [
        ch if unicodedata.category(ch)[0] in ("L", "M", "N") else " "
        for ch in value.lower()
    ]
    return _WHITESPACE_RE.sub(" ", "".join(kept)).strip()


def _normalise_str_list(
    values: Optional[Union[str, Sequence[str]]],
    normaliser,
) -> List[str]:
    if values is None:
        return []
    items: Sequence[Any] = [values] if isinstance(values, str) else values
    seen = set()
    result: List[str] = []
    for item in items:
        if not isinstance(item, str):
            continue
        norm = normaliser(item)
        if norm and norm not in seen:
            seen.add(norm)
            result.append(norm)
    return result


def _bounded_text(text: str, max_chars: int) -> str:
    """Bound text length while keeping both start and end context."""
    if not isinstance(text, str):
        return ""
    if len(text) <= max_chars:
        return text
    head = max_chars // 2
    tail = max_chars - head
    return f"{text[:head]} ... {text[-tail:]}"


def _parse_iso_datetime(value: Any) -> Tuple[Optional[datetime], bool]:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc), True
        return value.astimezone(timezone.utc), True
    if not isinstance(value, str) or not value.strip():
        return None, False
    candidate = value.strip()
    if candidate.endswith("Z"):
        candidate = candidate[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(candidate)
    except ValueError:
        return None, False
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc), True


def _deterministic_example_id(target_id: str, status: VerificationStatus) -> str:
    digest = hashlib.sha256(
        f"{target_id.strip().lower()}|{status.value}".encode("utf-8")
    ).hexdigest()[:12].upper()
    return f"FB-{digest}"


def _upsert_key(example: FeedbackExample) -> Tuple[str, str]:
    return (example.target_id.strip().lower(), example.decision.value)


def _dedupe_by_example_id(examples: Sequence[FeedbackExample]) -> List[FeedbackExample]:
    """Deduplicate by ``example_id`` keeping the newest timestamp (tie -> later index)."""
    chosen: Dict[str, Tuple[datetime, int, FeedbackExample]] = {}
    for idx, ex in enumerate(examples):
        ts = ex.created_at
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        ts_utc = ts.astimezone(timezone.utc)
        prev = chosen.get(ex.example_id)
        if prev is None or (ts_utc, idx) >= (prev[0], prev[1]):
            if prev is not None:
                logger.warning(
                    "Duplicate feedback example_id %r detected; keeping latest entry.",
                    ex.example_id,
                )
            chosen[ex.example_id] = (ts_utc, idx, ex)
    return sorted((entry[2] for entry in chosen.values()), key=lambda e: e.example_id)


def _upsert_in_place(
    existing: List[FeedbackExample],
    incoming: FeedbackExample,
    *,
    explicit_example_id: bool,
) -> List[FeedbackExample]:
    """Upsert by ``example_id`` or normalised ``(target_id, decision)``."""
    incoming_key = _upsert_key(incoming)
    updated: List[FeedbackExample] = []
    replaced = False

    for ex in existing:
        id_match = ex.example_id == incoming.example_id
        key_match = _upsert_key(ex) == incoming_key
        if id_match or key_match:
            if not replaced:
                if not explicit_example_id and key_match and not id_match:
                    incoming = incoming.model_copy(update={"example_id": ex.example_id})
                updated.append(incoming)
                replaced = True
            # Drop any additional duplicate matching id or key.
            continue
        updated.append(ex)

    if not replaced:
        updated.append(incoming)

    return _dedupe_by_example_id(updated)


# ---------------------------------------------------------------------------
# JSON store persistence (atomic writes, resilient reads)
# ---------------------------------------------------------------------------


def _parse_example_list(
    raw_payload: Any,
    source_label: str,
) -> List[FeedbackExample]:
    if isinstance(raw_payload, list):
        items = raw_payload
    elif isinstance(raw_payload, dict) and isinstance(raw_payload.get("examples"), list):
        items = raw_payload["examples"]
    else:
        logger.warning(
            "Feedback store %s has unexpected top-level JSON type %s; ignoring.",
            source_label,
            type(raw_payload).__name__,
        )
        return []

    valid: List[FeedbackExample] = []
    for idx, entry in enumerate(items):
        if not isinstance(entry, dict):
            logger.warning(
                "Skipping non-dict feedback entry at index %d in %s.",
                idx,
                source_label,
            )
            continue
        payload = dict(entry)
        # Allow decision aliases in seed/imported JSON while keeping strict enum validation.
        if "decision" in payload:
            try:
                status, canonical_label = normalize_decision(payload["decision"])
                payload["decision"] = status
                if not payload.get("label_text"):
                    payload["label_text"] = canonical_label
            except ValueError as exc:
                logger.warning(
                    "Skipping feedback entry at index %d in %s: %s",
                    idx,
                    source_label,
                    exc,
                )
                continue
        if not isinstance(payload.get("example_id"), str) or not payload["example_id"].strip():
            logger.warning(
                "Skipping feedback entry at index %d in %s: missing example_id.",
                idx,
                source_label,
            )
            continue
        if not isinstance(payload.get("target_id"), str) or not payload["target_id"].strip():
            logger.warning(
                "Skipping feedback entry at index %d in %s: missing target_id.",
                idx,
                source_label,
            )
            continue
        try:
            example = FeedbackExample.model_validate(payload)
        except ValidationError as exc:
            logger.warning(
                "Skipping malformed feedback entry %r at index %d in %s: %s",
                payload.get("example_id"),
                idx,
                source_label,
                exc.errors(include_url=False),
            )
            continue
        valid.append(example)

    return _dedupe_by_example_id(valid)


def load_store(store_path: Optional[Union[str, Path]] = None) -> List[FeedbackExample]:
    """Load validated ``FeedbackExample`` records from the JSON feedback store.

    Returns ``[]`` if the store does not exist, is empty, or is corrupted.
    Malformed individual entries are skipped with a warning; duplicate
    ``example_id`` entries collapse to the latest valid record.
    """
    path = resolve_store_path(store_path)
    if not path.exists():
        return []
    try:
        raw_text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        logger.warning("Could not read feedback store %s: %s", path, exc)
        return []

    if not raw_text.strip():
        return []

    try:
        raw_payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        logger.warning("Corrupted JSON in feedback store %s: %s", path, exc)
        return []

    return _parse_example_list(raw_payload, str(path))


def save_store(
    examples: Sequence[FeedbackExample],
    store_path: Optional[Union[str, Path]] = None,
) -> Path:
    """Atomically write validated ``FeedbackExample`` records to JSON storage."""
    path = resolve_store_path(store_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    deduped = _dedupe_by_example_id(examples)
    serialised = [ex.model_dump(mode="json") for ex in deduped]
    content = json.dumps(serialised, indent=2, ensure_ascii=False, sort_keys=True) + "\n"

    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(path.parent),
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
            tmp_file.write(content)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(str(tmp_path), str(path))
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            with contextlib.suppress(OSError):
                tmp_path.unlink()

    return path


def _extract_from_indicators(
    indicators: Sequence[Indicator],
) -> Tuple[List[str], List[str]]:
    upis: List[str] = []
    domains: List[str] = []
    for ind in indicators:
        if ind.type == IndicatorType.UPI_ID:
            upis.append(ind.value)
        elif ind.type == IndicatorType.DOMAIN:
            domains.append(ind.value)
        elif ind.type == IndicatorType.URL:
            host = _normalise_domain(ind.value)
            if host:
                domains.append(host)
    return (
        _normalise_str_list(upis, _normalise_upi),
        _normalise_str_list(domains, _normalise_domain),
    )


def record_decision(
    target_id: str,
    decision: Union[VerificationStatus, str],
    *,
    narrative: str = "",
    claimed_brand: Optional[str] = None,
    favicon_hash: Optional[str] = None,
    upi_ids: Optional[Sequence[str]] = None,
    domains: Optional[Sequence[str]] = None,
    fraud_type: Optional[str] = None,
    indicators: Optional[Sequence[Union[Indicator, Dict[str, Any]]]] = None,
    taxonomy_answers: Optional[Sequence[Union[TaxonomyAnswer, Dict[str, Any]]]] = None,
    analyst_notes: str = "",
    example_id: Optional[str] = None,
    store_path: Optional[Union[str, Path]] = None,
    label_text: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    created_at: Optional[datetime] = None,
) -> FeedbackExample:
    """Persist an officer verification decision as a validated ``FeedbackExample``.

    Accepts ``VerificationStatus`` values as well as aliases such as
    ``"Confirmed Fraud"`` -> ``verified_fraud`` and ``"False Positive"`` ->
    ``false_positive``. Performs atomic upsert by ``example_id`` or normalised
    ``(target_id, decision)``.
    """
    if not isinstance(target_id, str) or not target_id.strip():
        raise ValueError("target_id must be a non-empty string.")
    clean_target = target_id.strip()

    status, canonical_label = normalize_decision(decision)
    final_label = label_text.strip() if isinstance(label_text, str) and label_text.strip() else canonical_label

    validated_indicators = [
        ind if isinstance(ind, Indicator) else Indicator.model_validate(ind)
        for ind in (indicators or [])
    ]
    validated_taxonomy = [
        ans if isinstance(ans, TaxonomyAnswer) else TaxonomyAnswer.model_validate(ans)
        for ans in (taxonomy_answers or [])
    ]

    inferred_upis, inferred_domains = _extract_from_indicators(validated_indicators)
    norm_upis = (
        inferred_upis
        if upi_ids is None
        else _normalise_str_list(upi_ids, _normalise_upi)
    )
    norm_domains = (
        inferred_domains
        if domains is None
        else _normalise_str_list(domains, _normalise_domain)
    )

    meta = dict(metadata or {})
    raw_narrative = narrative if isinstance(narrative, str) else ""
    if len(raw_narrative) > MAX_STORED_NARRATIVE_CHARS:
        meta["narrative_truncated"] = True
        meta["original_narrative_len"] = len(raw_narrative)
        stored_narrative = _bounded_text(raw_narrative, MAX_STORED_NARRATIVE_CHARS)
    else:
        stored_narrative = raw_narrative

    explicit_id = isinstance(example_id, str) and bool(example_id.strip())
    final_example_id = (
        example_id.strip()
        if explicit_id
        else _deterministic_example_id(clean_target, status)
    )

    ts = created_at
    if ts is not None and ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)

    record = FeedbackExample(
        example_id=final_example_id,
        target_id=clean_target,
        decision=status,
        label_text=final_label,
        narrative=stored_narrative,
        claimed_brand=claimed_brand.strip() if isinstance(claimed_brand, str) and claimed_brand.strip() else None,
        favicon_hash=_normalise_favicon(favicon_hash),
        upi_ids=norm_upis,
        domains=norm_domains,
        fraud_type=fraud_type.strip() if isinstance(fraud_type, str) and fraud_type.strip() else None,
        indicators=validated_indicators,
        taxonomy_answers=validated_taxonomy,
        analyst_notes=analyst_notes if isinstance(analyst_notes, str) else "",
        created_at=ts if ts is not None else datetime.now(timezone.utc),
        metadata=meta,
    )

    existing = load_store(store_path)
    updated = _upsert_in_place(existing, record, explicit_example_id=explicit_id)
    save_store(updated, store_path)

    # Return the final stored record (preserves existing example_id on key upsert).
    for item in updated:
        if _upsert_key(item) == _upsert_key(record) or item.example_id == record.example_id:
            return item
    return record


def seed_from_json(
    seed_path: Union[str, Path],
    store_path: Optional[Union[str, Path]] = None,
) -> List[FeedbackExample]:
    """Load fixture records (e.g. ``data/fixtures/feedback_seed.json``) into the store.

    Malformed individual entries are skipped with warnings. Upsert is atomic and
    idempotent across repeated runs.
    """
    src = Path(seed_path)
    if not src.exists():
        raise FileNotFoundError(f"Feedback seed file not found: {src}")

    try:
        raw_text = src.read_text(encoding="utf-8")
        raw_payload = json.loads(raw_text)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        logger.warning("Could not parse feedback seed file %s: %s", src, exc)
        return []

    seeded_examples = _parse_example_list(raw_payload, str(src))
    if not seeded_examples:
        return []

    current = load_store(store_path)
    for item in seeded_examples:
        current = _upsert_in_place(current, item, explicit_example_id=True)
    save_store(current, store_path)
    return seeded_examples


# ---------------------------------------------------------------------------
# Read-only SQLite adapter for Member 2's `verifications` table
# ---------------------------------------------------------------------------


def _parse_json_or_csv_list(raw: Any, normaliser) -> List[str]:
    if raw is None:
        return []
    if isinstance(raw, list):
        return _normalise_str_list(raw, normaliser)
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return []
        if text.startswith("["):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, list):
                    return _normalise_str_list(parsed, normaliser)
            except json.JSONDecodeError:
                pass
        return _normalise_str_list([part.strip() for part in text.split(",")], normaliser)
    return []


def load_from_sqlite(db_path: Union[str, Path]) -> List[FeedbackExample]:
    """Read-only adapter over Member 2's SQLite ``verifications`` table.

    Opens ``db_path`` strictly via SQLite URI ``mode=ro`` (and sets
    ``PRAGMA query_only = ON``) so this module never creates or modifies the
    database. Handles missing files, missing tables, missing optional columns,
    corrupted DBs, and invalid status values gracefully by logging a warning
    and returning the valid subset (or ``[]``).

    JOIN GAP FOR MEMBER 2 (documented intentionally):
        In ``backend/core/db.py``, ``verifications`` currently stores only
        ``(target_id, status, analyst_notes, updated_at)`` with NO foreign key
        linking ``target_id`` (which may be a domain, URL, or UPI ID) back to
        ``complaints(id, source, narrative, reported_at, amount_inr)``, and it
        does not store ``claimed_brand``, ``favicon_hash``, ``upi_ids``,
        ``domains``, ``fraud_type``, ``indicators``, or ``taxonomy_answers``.
        To support full M5 retrieval directly from SQLite, Member 2 should add
        either a target-to-complaint join table or snapshot columns on
        ``verifications``. When ``complaints`` exists and has an exact
        ``id = target_id`` match, this adapter opportunistically reads
        ``complaints.narrative`` and marks ``metadata["narrative_source"]``;
        otherwise ``narrative`` remains empty and ``metadata["join_gap"]``
        records the limitation explicitly.
    """
    path = Path(db_path)
    if not path.exists() or not path.is_file():
        logger.warning("SQLite database not found for read-only feedback load: %s", path)
        return []

    ro_uri = f"{path.resolve().as_uri()}?mode=ro"
    results: List[FeedbackExample] = []

    try:
        with contextlib.closing(sqlite3.connect(ro_uri, uri=True)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA query_only = ON")

            tables = {
                row["name"]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if "verifications" not in tables:
                logger.warning("SQLite database %s has no 'verifications' table.", path)
                return []

            columns = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(verifications)").fetchall()
            }
            required = {"target_id", "status"}
            if not required.issubset(columns):
                logger.warning(
                    "SQLite 'verifications' table in %s missing required columns %s.",
                    path,
                    sorted(required - columns),
                )
                return []

            optional_cols = [
                col
                for col in (
                    "analyst_notes",
                    "updated_at",
                    "label_text",
                    "narrative",
                    "claimed_brand",
                    "favicon_hash",
                    "upi_ids",
                    "domains",
                    "fraud_type",
                )
                if col in columns
            ]
            select_cols = ["target_id", "status", *optional_cols]
            rows = conn.execute(
                f"SELECT {', '.join(select_cols)} FROM verifications"
            ).fetchall()

            complaint_narratives: Dict[str, str] = {}
            if "complaints" in tables:
                comp_cols = {
                    row["name"]
                    for row in conn.execute("PRAGMA table_info(complaints)").fetchall()
                }
                if {"id", "narrative"}.issubset(comp_cols):
                    for crow in conn.execute("SELECT id, narrative FROM complaints").fetchall():
                        if isinstance(crow["id"], str) and isinstance(crow["narrative"], str):
                            complaint_narratives[crow["id"]] = crow["narrative"]

            for row in rows:
                target_id = row["target_id"]
                raw_status = row["status"]
                if not isinstance(target_id, str) or not target_id.strip():
                    logger.warning("Skipping SQLite verification row with empty target_id.")
                    continue
                try:
                    status, canonical_label = normalize_decision(raw_status)
                except ValueError as exc:
                    logger.warning(
                        "Skipping SQLite verification row %r: %s", target_id, exc
                    )
                    continue

                keys = set(row.keys())
                analyst_notes = row["analyst_notes"] if "analyst_notes" in keys and isinstance(row["analyst_notes"], str) else ""
                raw_label = row["label_text"] if "label_text" in keys and isinstance(row["label_text"], str) else ""
                label_text = raw_label.strip() or canonical_label

                updated_dt, parsed_ok = (
                    _parse_iso_datetime(row["updated_at"])
                    if "updated_at" in keys
                    else (None, False)
                )

                clean_target_id = target_id.strip()
                narrative = ""
                narrative_source = "unavailable_join_gap"
                if "narrative" in keys and isinstance(row["narrative"], str) and row["narrative"].strip():
                    narrative = row["narrative"]
                    narrative_source = "verifications.narrative"
                elif clean_target_id in complaint_narratives:
                    narrative = complaint_narratives[clean_target_id]
                    narrative_source = "complaints_exact_id_match"

                claimed_brand = (
                    row["claimed_brand"].strip()
                    if "claimed_brand" in keys
                    and isinstance(row["claimed_brand"], str)
                    and row["claimed_brand"].strip()
                    else None
                )
                favicon_hash = (
                    _normalise_favicon(row["favicon_hash"])
                    if "favicon_hash" in keys
                    else None
                )
                upi_ids = (
                    _parse_json_or_csv_list(row["upi_ids"], _normalise_upi)
                    if "upi_ids" in keys
                    else []
                )
                domains = (
                    _parse_json_or_csv_list(row["domains"], _normalise_domain)
                    if "domains" in keys
                    else []
                )
                fraud_type = (
                    row["fraud_type"].strip()
                    if "fraud_type" in keys
                    and isinstance(row["fraud_type"], str)
                    and row["fraud_type"].strip()
                    else None
                )

                meta: Dict[str, Any] = {
                    "source": "sqlite_verifications_ro",
                    "narrative_source": narrative_source,
                    "join_gap": (
                        "verifications table lacks FK/join to complaints and indicator "
                        "columns (claimed_brand, favicon_hash, upi_ids, domains, "
                        "fraud_type, indicators, taxonomy_answers)."
                    ),
                }
                if not parsed_ok and "updated_at" in keys:
                    meta["updated_at_parse_warning"] = True

                if len(narrative) > MAX_STORED_NARRATIVE_CHARS:
                    meta["narrative_truncated"] = True
                    meta["original_narrative_len"] = len(narrative)
                    narrative = _bounded_text(narrative, MAX_STORED_NARRATIVE_CHARS)

                results.append(
                    FeedbackExample(
                        example_id=_deterministic_example_id(target_id, status),
                        target_id=target_id.strip(),
                        decision=status,
                        label_text=label_text,
                        narrative=narrative,
                        claimed_brand=claimed_brand,
                        favicon_hash=favicon_hash,
                        upi_ids=upi_ids,
                        domains=domains,
                        fraud_type=fraud_type,
                        analyst_notes=analyst_notes,
                        created_at=updated_dt if updated_dt is not None else _UTC_EPOCH,
                        metadata=meta,
                    )
                )
    except sqlite3.Error as exc:
        logger.warning("SQLite error during read-only feedback load from %s: %s", path, exc)
        return []

    return _dedupe_by_example_id(results)


# ---------------------------------------------------------------------------
# Deterministic nearest-example retrieval & context formatting
# ---------------------------------------------------------------------------


def _coerce_examples(
    examples: Sequence[Union[FeedbackExample, Dict[str, Any]]],
) -> List[FeedbackExample]:
    parsed: List[FeedbackExample] = []
    for idx, item in enumerate(examples):
        if isinstance(item, FeedbackExample):
            parsed.append(item)
        elif isinstance(item, dict):
            nested = item.get("example")
            candidate = nested if isinstance(nested, (FeedbackExample, dict)) else item
            if isinstance(candidate, FeedbackExample):
                parsed.append(candidate)
            else:
                result = _parse_example_list([candidate], f"in_memory[{idx}]")
                parsed.extend(result)
        else:
            logger.warning(
                "Skipping unsupported in-memory feedback entry type %s at index %d.",
                type(item).__name__,
                idx,
            )
    return _dedupe_by_example_id(parsed)


def _score_example(
    example: FeedbackExample,
    *,
    q_upis: List[str],
    q_favicon: Optional[str],
    q_domains: List[str],
    q_brand_norm: str,
    q_narrative_lower: str,
) -> Tuple[float, List[str]]:
    score = 0.0
    reasons: List[str] = []

    # 1. Exact UPI ID match (highest weight)
    if q_upis and example.upi_ids:
        ex_upis = set(_normalise_str_list(example.upi_ids, _normalise_upi))
        matched_upis = sorted(set(q_upis) & ex_upis)
        if matched_upis:
            extra = min(
                SCORE_WEIGHTS["upi_extra_cap"],
                SCORE_WEIGHTS["upi_extra_per_match"] * (len(matched_upis) - 1),
            )
            score += SCORE_WEIGHTS["upi_exact"] + extra
            reasons.append(f"exact_upi_match:{','.join(matched_upis)}")

    # 2. Exact favicon hash match
    ex_favicon = _normalise_favicon(example.favicon_hash)
    if q_favicon and ex_favicon and q_favicon == ex_favicon:
        score += SCORE_WEIGHTS["favicon_exact"]
        reasons.append(f"exact_favicon_hash:{q_favicon}")

    # 3. Domain match: exact > subdomain > fuzzy (rapidfuzz on TLD-stripped stems)
    if q_domains and example.domains:
        ex_domains = _normalise_str_list(example.domains, _normalise_domain)
        exact_domains = sorted(set(q_domains) & set(ex_domains))
        if exact_domains:
            score += SCORE_WEIGHTS["domain_exact"]
            reasons.append(f"exact_domain_match:{','.join(exact_domains)}")
        else:
            subdomain_pair: Optional[Tuple[str, str]] = None
            for qd in sorted(q_domains):
                for ed in sorted(ex_domains):
                    if ("." in ed and qd.endswith(f".{ed}")) or (
                        "." in qd and ed.endswith(f".{qd}")
                    ):
                        subdomain_pair = (qd, ed)
                        break
                if subdomain_pair is not None:
                    break
            if subdomain_pair is not None:
                score += SCORE_WEIGHTS["domain_subdomain"]
                reasons.append(
                    f"subdomain_domain_match:{subdomain_pair[0]}~{subdomain_pair[1]}"
                )
            else:
                best_sim = 0.0
                best_pair: Optional[Tuple[str, str]] = None
                for qd in sorted(q_domains):
                    q_stem = _domain_stem(qd)
                    if not q_stem:
                        continue
                    q_words = _WHITESPACE_RE.sub(" ", re.sub(r"[-_.]+", " ", q_stem)).strip()
                    for ed in sorted(ex_domains):
                        e_stem = _domain_stem(ed)
                        if not e_stem:
                            continue
                        e_words = _WHITESPACE_RE.sub(" ", re.sub(r"[-_.]+", " ", e_stem)).strip()
                        sim = 0.5 * float(fuzz.ratio(q_stem, e_stem)) + 0.5 * float(
                            fuzz.token_set_ratio(q_words, e_words)
                        )
                        if sim > best_sim:
                            best_sim = sim
                            best_pair = (qd, ed)
                if best_pair is not None and best_sim >= FUZZY_DOMAIN_MIN_SIM:
                    score += SCORE_WEIGHTS["domain_fuzzy_max"] * (best_sim / 100.0)
                    reasons.append(
                        f"fuzzy_domain_match:{best_pair[0]}~{best_pair[1]}({best_sim:.1f})"
                    )

    # 4. Claimed brand match (normalised exact / rapidfuzz)
    ex_brand_norm = _normalise_brand(example.claimed_brand)
    if q_brand_norm and ex_brand_norm:
        if q_brand_norm == ex_brand_norm:
            score += SCORE_WEIGHTS["brand_exact"]
            reasons.append(f"exact_brand_match:{q_brand_norm}")
        else:
            brand_sim = 0.5 * float(fuzz.ratio(q_brand_norm, ex_brand_norm)) + 0.5 * float(
                fuzz.token_set_ratio(q_brand_norm, ex_brand_norm)
            )
            if brand_sim >= FUZZY_BRAND_MIN_SIM:
                score += SCORE_WEIGHTS["brand_fuzzy_max"] * (brand_sim / 100.0)
                reasons.append(
                    f"fuzzy_brand_match:{q_brand_norm}~{ex_brand_norm}({brand_sim:.1f})"
                )

    # 5. Narrative token similarity (rapidfuzz token_set_ratio, bounded length)
    if q_narrative_lower and example.narrative:
        ex_narr_lower = _bounded_text(
            example.narrative, MAX_SCORING_NARRATIVE_CHARS
        ).lower().strip()
        if ex_narr_lower:
            narr_sim = float(fuzz.token_set_ratio(q_narrative_lower, ex_narr_lower))
            if narr_sim >= NARRATIVE_MIN_SIM:
                score += SCORE_WEIGHTS["narrative_token_max"] * (narr_sim / 100.0)
                reasons.append(f"narrative_token_sim:{narr_sim:.1f}")

    return round(score, 4), reasons


def retrieve_few_shot(
    narrative: str = "",
    *,
    claimed_brand: Optional[str] = None,
    favicon_hash: Optional[str] = None,
    upi_ids: Optional[Sequence[str]] = None,
    domains: Optional[Sequence[str]] = None,
    k: int = 3,
    min_score: float = 0.01,
    include_statuses: Optional[Sequence[Union[VerificationStatus, str]]] = None,
    examples: Optional[Sequence[Union[FeedbackExample, Dict[str, Any]]]] = None,
    store_path: Optional[Union[str, Path]] = None,
) -> List[Dict[str, Any]]:
    """Retrieve the top-``k`` officer-labelled reference examples deterministically.

    By default, only ``verified_fraud`` and ``false_positive`` records are
    eligible; ``needs_review`` and ``pending`` records are excluded unless
    explicitly requested via ``include_statuses``.

    Deterministic scoring hierarchy (see ``SCORE_WEIGHTS``):
        exact UPI ID > exact favicon hash > exact/subdomain/fuzzy domain >
        exact/fuzzy claimed brand > narrative ``token_set_ratio``.
    Ties break deterministically by ``(-score, example_id)``.

    Returns JSON-serialisable dicts containing ``example``, ``score``,
    ``match_reasons``, ``example_id``, ``decision``, ``label_text``, and
    ``is_reference_context_only=True``. Retrieved examples are reference
    context only — never ground-truth proof.
    """
    if k <= 0:
        return []

    if include_statuses is None:
        allowed_statuses = set(DEFAULT_RETRIEVAL_STATUSES)
    else:
        allowed_statuses = {normalize_decision(s)[0] for s in include_statuses}

    candidates = (
        load_store(store_path) if examples is None else _coerce_examples(examples)
    )
    if not candidates or not allowed_statuses:
        return []

    q_upis = _normalise_str_list(upi_ids, _normalise_upi)
    q_favicon = _normalise_favicon(favicon_hash)
    q_domains = _normalise_str_list(domains, _normalise_domain)
    q_brand_norm = _normalise_brand(claimed_brand)
    q_narrative_lower = (
        _bounded_text(narrative, MAX_SCORING_NARRATIVE_CHARS).lower().strip()
        if isinstance(narrative, str)
        else ""
    )

    if not any((q_upis, q_favicon, q_domains, q_brand_norm, q_narrative_lower)):
        return []

    threshold = max(0.0, float(min_score))
    scored: List[Tuple[float, str, FeedbackExample, List[str]]] = []
    for ex in candidates:
        if ex.decision not in allowed_statuses:
            continue
        score, reasons = _score_example(
            ex,
            q_upis=q_upis,
            q_favicon=q_favicon,
            q_domains=q_domains,
            q_brand_norm=q_brand_norm,
            q_narrative_lower=q_narrative_lower,
        )
        if score > 0.0 and score >= threshold:
            scored.append((score, ex.example_id, ex, reasons))

    scored.sort(key=lambda item: (-item[0], item[1]))

    results: List[Dict[str, Any]] = []
    for score, example_id, ex, reasons in scored[:k]:
        results.append(
            {
                "example_id": example_id,
                "decision": ex.decision.value,
                "label_text": ex.label_text or CANONICAL_LABELS[ex.decision],
                "score": score,
                "match_reasons": reasons,
                "is_reference_context_only": True,
                "example": ex.model_dump(mode="json"),
            }
        )
    return results


def _unwrap_example_for_context(
    item: Any,
) -> Optional[Tuple[Dict[str, Any], Optional[float], List[str]]]:
    if isinstance(item, FeedbackExample):
        return item.model_dump(mode="json"), None, []
    if not isinstance(item, dict):
        return None
    nested = item.get("example")
    if isinstance(nested, FeedbackExample):
        ex_dict = nested.model_dump(mode="json")
    elif isinstance(nested, dict):
        ex_dict = dict(nested)
    else:
        ex_dict = dict(item)
    score_val = item.get("score")
    score = float(score_val) if isinstance(score_val, (int, float)) else None
    raw_reasons = item.get("match_reasons")
    reasons = [str(r) for r in raw_reasons] if isinstance(raw_reasons, list) else []
    # Preserve top-level overrides when wrapped.
    for key in ("example_id", "decision", "label_text"):
        if key in item and not ex_dict.get(key):
            ex_dict[key] = item[key]
    return ex_dict, score, reasons


def _inline_text(value: Any) -> str:
    return _WHITESPACE_RE.sub(" ", str(value)).strip()


def format_few_shot_context(
    examples: Sequence[Any],
    max_chars: int = 1800,
) -> str:
    """Format retrieved officer-labelled examples into a bounded prompt block.

    Accepts retrieval hit dicts from ``retrieve_few_shot``, ``FeedbackExample``
    instances, or plain ``FeedbackExample``-shaped dicts. Output never exceeds
    ``max_chars`` and explicitly labels examples as non-proof reference context.
    """
    if not examples or max_chars <= 0:
        return ""

    if max_chars <= len(REFERENCE_CONTEXT_HEADER):
        return REFERENCE_CONTEXT_HEADER[:max_chars]

    lines: List[str] = [REFERENCE_CONTEXT_HEADER]
    used_len = len(REFERENCE_CONTEXT_HEADER)

    for raw_item in examples:
        unwrapped = _unwrap_example_for_context(raw_item)
        if unwrapped is None:
            continue
        ex_dict, score, reasons = unwrapped

        ex_id = _inline_text(ex_dict.get("example_id") or "unknown")
        raw_decision = ex_dict.get("decision")
        if isinstance(raw_decision, VerificationStatus):
            decision_str = raw_decision.value
        else:
            decision_str = _inline_text(raw_decision or "")
        label = _inline_text(ex_dict.get("label_text") or decision_str or "unlabelled")
        target = _inline_text(ex_dict.get("target_id") or "")

        meta_parts = [f"target={target}"] if target else []
        if ex_dict.get("claimed_brand"):
            meta_parts.append(f"brand={_inline_text(ex_dict['claimed_brand'])}")
        if ex_dict.get("fraud_type"):
            meta_parts.append(f"fraud_type={_inline_text(ex_dict['fraud_type'])}")
        upis = ex_dict.get("upi_ids")
        if isinstance(upis, list) and upis:
            meta_parts.append(f"upi={','.join(_inline_text(u) for u in upis[:3])}")
        doms = ex_dict.get("domains")
        if isinstance(doms, list) and doms:
            meta_parts.append(f"domain={','.join(_inline_text(d) for d in doms[:3])}")
        if reasons:
            meta_parts.append(f"match={';'.join(_inline_text(r) for r in reasons[:4])}")
        if score is not None:
            meta_parts.append(f"score={score}")

        header_line = f"- [{ex_id}] {label}"
        if decision_str:
            header_line += f" ({decision_str})"
        if meta_parts:
            header_line += " | " + " | ".join(meta_parts)

        raw_narr = ex_dict.get("narrative")
        narr_snippet = ""
        if isinstance(raw_narr, str) and raw_narr.strip():
            collapsed = _inline_text(raw_narr)
            if len(collapsed) > MAX_CONTEXT_NARRATIVE_CHARS:
                collapsed = collapsed[: MAX_CONTEXT_NARRATIVE_CHARS - 3].rstrip() + "..."
            narr_snippet = f"\n  narrative: {collapsed}"

        block = header_line + narr_snippet
        addition_len = 1 + len(block)  # preceding newline

        if used_len + addition_len <= max_chars:
            lines.append(block)
            used_len += addition_len
        elif len(lines) == 1:
            remaining = max_chars - used_len - 1
            if remaining > 3:
                lines.append(block[: remaining - 3].rstrip() + "...")
            break
        else:
            break

    return "\n".join(lines)


__all__ = [
    "CANONICAL_LABELS",
    "DEFAULT_RETRIEVAL_STATUSES",
    "DEFAULT_STORE_PATH",
    "FEEDBACK_STORE_ENV",
    "FUZZY_BRAND_MIN_SIM",
    "FUZZY_DOMAIN_MIN_SIM",
    "MAX_CONTEXT_NARRATIVE_CHARS",
    "MAX_SCORING_NARRATIVE_CHARS",
    "MAX_STORED_NARRATIVE_CHARS",
    "NARRATIVE_MIN_SIM",
    "REFERENCE_CONTEXT_HEADER",
    "SCORE_WEIGHTS",
    "format_few_shot_context",
    "load_from_sqlite",
    "load_store",
    "normalize_decision",
    "record_decision",
    "resolve_store_path",
    "retrieve_few_shot",
    "save_store",
    "seed_from_json",
]
