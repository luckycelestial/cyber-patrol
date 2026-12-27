"""M2 — Fraud Classification & Explainability (brand-then-verify, questions-then-score).

Follows Cyber-Patrol Section 5 design:
1. Step 1 (Brand extraction — text-only MVP, no vision model):
   Uses `backend.ai.llm_client.get_llm_client()` with `prompts/brand_v1.txt` and JSON schema
   output to extract `claimed_brand` + verbatim `evidence` (with deterministic fallback).
2. Step 2 (Brand-vs-domain check — deterministic, zero network calls):
   Compares `claimed_brand` against observed URLs/domains using confusable/typosquat
   normalisation (`1`->`i`/`l`, `rn`->`m`, `0`->`o`, etc.), combo-squat/subdomain checks,
   and `rapidfuzz` similarity.
3. Step 3 (Fixed yes/no taxonomy questions — Adaptive Linguistic Prompting shape):
   Uses `prompts/classify_v1.txt` + JSON schema built dynamically from
   `contracts/fraud_taxonomy.json`. Supports optional M5 `few_shot_examples`.
   - Grounding guard removes hallucinated evidence quotes (and downgrades unsupported
     LLM `answer=True` assertions when uncorroborated).
   - Never emits a free-form risk score (Member 2's `scorer.py` owns risk scoring).
   - Derives `fraud_type` deterministically from answered yes/no questions +
     `category_rules` (LLM suggestion only breaks ties or applies when corroborated).
   - Falls back to `"Suspicious - category undetermined"` on low confidence,
     insufficient/ambiguous evidence, or conflicting answers.
4. Graceful degradation:
   If the LLM is unavailable, times out, raises, or returns malformed JSON, falls back
   to deterministic keyword/indicator heuristics with `degraded=True`, explicit
   `degradation_reason`, and lower honest confidence.

No external network calls outside `backend.ai.llm_client`.
Every result carries `is_recommendation=True` (advisory only, never proof of fraud).
"""
from __future__ import annotations

import json
import logging
import math
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple
from urllib.parse import urlparse

from rapidfuzz import fuzz

from contracts.schemas import (
    ClassificationResult,
    FeedbackExample,
    Indicator,
    RedFlagReason,
    TaxonomyAnswer,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Paths & safe bounds
# ---------------------------------------------------------------------------
_MODULE_DIR = Path(__file__).resolve().parent
_PROMPTS_DIR = _MODULE_DIR / "prompts"
_BRAND_PROMPT_PATH = _PROMPTS_DIR / "brand_v1.txt"
_CLASSIFY_PROMPT_PATH = _PROMPTS_DIR / "classify_v1.txt"
_DEFAULT_TAXONOMY_PATH = _MODULE_DIR.parents[1] / "contracts" / "fraud_taxonomy.json"

MAX_BRAND_FIELD_CHARS = 1200
MAX_NARRATIVE_CHARS = 4000
MAX_PAGE_TEXT_CHARS = 5000
MAX_FORMS_CHARS = 2000
MAX_STRUCTURED_CHARS = 2000
MAX_FEW_SHOT_CHARS = 1800
MAX_TOTAL_PROMPT_CHARS = 14000
MAX_DETERMINISTIC_CHARS = 200_000
MAX_GROUNDING_CORPUS_CHARS = 500_000
MAX_EVIDENCE_ITEMS = 6
MAX_QUOTE_CHARS = 240

# Tamil numerals ௦-௯ -> ASCII 0-9
_TAMIL_DIGIT_MAP = str.maketrans("௦௧௨௩௪௫௬௭௮௯", "0123456789")

# Refanging helpers (local string normalisation only; zero network calls)
_REFANG_SUBS: List[Tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bh\s*x\s*x\s*p\s*s\s*:?\s*/\s*/", re.IGNORECASE), "https://"),
    (re.compile(r"\bh\s*x\s*x\s*p\s*:?\s*/\s*/", re.IGNORECASE), "http://"),
    (re.compile(r"\bh\s+t\s+t\s+p\s+s\s*:\s*/\s*/", re.IGNORECASE), "https://"),
    (re.compile(r"\bh\s+t\s+t\s+p\s*:\s*/\s*/", re.IGNORECASE), "http://"),
    (re.compile(r"\bhxxps\b", re.IGNORECASE), "https"),
    (re.compile(r"\bhxxp\b", re.IGNORECASE), "http"),
    (re.compile(r"\s*\[\s*:\s*\]\s*"), ":"),
    (re.compile(r"\s*\(\s*:\s*\)\s*"), ":"),
    (re.compile(r"\s*\[\s*(?:\.|dot)\s*\]\s*", re.IGNORECASE), "."),
    (re.compile(r"\s*\(\s*(?:\.|dot)\s*\)\s*", re.IGNORECASE), "."),
    (re.compile(r"\s+\.(?=[a-zA-Z])"), "."),
    (re.compile(r"(?<=[a-zA-Z0-9])\.\s+(?=(?:example|test|invalid|com|in|org|net|gov|co|io|app|xyz|info|biz|me|ly|online|site|shop|club|top)\b)", re.IGNORECASE), "."),
    (re.compile(r"\s*/\s*(?=[a-zA-Z0-9_-]+(?:[/?#]|$))"), "/"),
]

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_URL_RE = re.compile(r"https?://[^\s<>'\"(),;]+", re.IGNORECASE)
_DOMAIN_RE = re.compile(
    r"(?<![@\w.-])(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+"
    r"(?:example|test|invalid|com|in|org|net|gov|edu|co|io|app|xyz|info|biz|me|ly|online|site|shop|club|top|live|pay|bank)"
    r"(?![\w.-])",
    re.IGNORECASE,
)

# Multi-part public suffixes common in India
_MULTI_PART_SUFFIXES = (
    "co.in", "gov.in", "nic.in", "ac.in", "edu.in", "org.in", "net.in",
    "co.uk", "org.uk", "gov.uk", "com.au",
)

# Noise tokens ignored when matching brand core tokens against clean SLDs
_GENERIC_BRAND_WORDS: Set[str] = {
    "official", "portal", "online", "support", "help", "helpdesk", "care",
    "service", "services", "ltd", "pvt", "limited", "inc", "corp", "company",
    "app", "website", "site", "page", "city", "public", "national", "india",
    "indian", "the", "of", "for", "and",
}

# Benign subdomains that do not indicate impersonation on a clean official SLD
_BENIGN_SUBDOMAINS: Set[str] = {
    "www", "support", "help", "info", "docs", "mail", "catalog", "en", "ta",
    "portal", "my", "home", "about", "status", "m",
}

# Lure/action tokens indicating combo-squatting when attached to a brand in an SLD
_COMBO_LURE_TOKENS: Set[str] = {
    "kyc", "verify", "verification", "update", "login", "signin", "sign",
    "secure", "security", "alert", "alerts", "reward", "rewards", "bonus",
    "claim", "refund", "cashback", "prize", "win", "bill", "bills", "pay",
    "payment", "payments", "customs", "track", "tracking", "parcel", "courier",
    "subsidy", "loan", "loans", "approval", "offer", "offers", "deal", "deals",
    "helpdesk", "account", "acct", "unlock", "block", "blocked", "suspend",
    "otp", "pin", "cvv", "register", "reg", "crypto", "double", "profit",
    "profits", "task", "tasks", "job", "jobs", "income", "promo", "free",
    "now", "fast", "instant", "urgent", "renewal", "renew", "disconnect",
}

_SHORTENER_DOMAINS: Set[str] = {
    "bit.ly", "tinyurl.com", "t.co", "cutt.ly", "is.gd", "rb.gy",
    "shorturl.at", "ow.ly", "goo.gl", "tiny.cc", "rebrand.ly", "buff.ly",
}

_DEFANG_MARKER_RE = re.compile(
    r"hxxps?://|\[\.\]|\(\.\)|\[dot\]|\(dot\)|\[:\]|\(:\)|h\s+t\s+t\s+p\s*s?\s*:\s*/\s*/",
    re.IGNORECASE,
)

# Common/regional brand cues strictly for offline/degraded fallback and typosquat grounding.
# Includes synthetic demo brand labels (e.g., DemoBank, PM Subsidy, Public Library);
# degraded-mode brand accuracy reflects these seed entries, whereas live mode uses the LLM.
_KNOWN_BRANDS: List[Tuple[str, Tuple[str, ...]]] = [
    ("DemoBank", ("demobank", "demo bank")),
    ("TNEB", ("tneb", "tangedco")),
    ("India Post", ("india post", "indiapost")),
    ("PM Subsidy", ("pm subsidy", "pm-subsidy", "pm yojana")),
    ("Amazon", ("amazon",)),
    ("Flipkart", ("flipkart",)),
    ("Public Library", ("public library", "city public library")),
    ("SBI", ("state bank of india", "sbi", "yono sbi")),
    ("HDFC Bank", ("hdfc bank", "hdfc")),
    ("ICICI Bank", ("icici bank", "icici")),
    ("Axis Bank", ("axis bank", "axisbank")),
    ("RBI", ("reserve bank of india", "rbi")),
    ("UIDAI", ("uidai", "aadhaar")),
    ("EPFO", ("epfo",)),
    ("IRCTC", ("irctc",)),
    ("Income Tax", ("income tax department", "income tax")),
    ("Paytm", ("paytm",)),
    ("PhonePe", ("phonepe", "phone pe")),
    ("Google Pay", ("google pay", "gpay")),
    ("Airtel", ("airtel",)),
    ("Jio", ("reliance jio", "jio")),
    ("BSNL", ("bsnl",)),
    ("BESCOM", ("bescom",)),
    ("BlueDart", ("bluedart", "blue dart")),
    ("DTDC", ("dtdc",)),
    ("DHL", ("dhl",)),
    ("FedEx", ("fedex",)),
    ("Google", ("google",)),
    ("Microsoft", ("microsoft",)),
    ("Apple", ("apple",)),
    ("Netflix", ("netflix",)),
]

# Confusable / typosquat character replacements (single-char and digraphs)
_CONFUSABLE_DIGRAPHS: List[Tuple[str, str]] = [
    ("rn", "m"),
    ("vv", "w"),
    ("cl", "d"),
    ("nn", "m"),
]

_CONFUSABLE_MAP_I = str.maketrans({
    "0": "o",
    "1": "i",
    "3": "e",
    "4": "a",
    "5": "s",
    "6": "g",
    "7": "t",
    "8": "b",
    "@": "a",
    "$": "s",
})

_CONFUSABLE_MAP_L = str.maketrans({
    "0": "o",
    "1": "l",
    "3": "e",
    "4": "a",
    "5": "s",
    "6": "g",
    "7": "t",
    "8": "b",
    "@": "a",
    "$": "s",
})

# Risk question IDs that conflict with `benign_informational_context=True`
_RISK_CONFLICT_QUESTIONS: Set[str] = {
    "requests_credentials",
    "requests_payment",
    "uses_urgency_or_threat",
    "unrealistic_returns_or_offers",
    "off_platform_contact",
    "domain_brand_mismatch",
    "obfuscated_or_suspicious_links",
}

# Website-type alignment map for deterministic category tie-breaking
_CATEGORY_WEBSITE_TYPES: Dict[str, Set[str]] = {
    "kyc_phishing": {"banking_portal"},
    "brand_reward_phishing": {"banking_portal", "ecommerce_marketplace", "customer_support"},
    "utility_bill_scam": {"utility_billing"},
    "fake_loan_app": {"loan_app"},
    "investment_crypto_scam": {"investment_platform"},
    "job_task_scam": {"job_portal"},
    "courier_customs_scam": {"courier_tracking"},
    "government_scheme_scam": {"government_scheme"},
    "benign_legitimate": {"informational_site", "customer_support"},
}

# Domain-vocabulary tie-breaking cues (grounded checks only — NOT scoring weights)
_CATEGORY_CUE_PATTERNS: Dict[str, List[re.Pattern[str]]] = {
    "kyc_phishing": [
        re.compile(r"\bkyc\b", re.IGNORECASE),
        re.compile(r"\botp\b", re.IGNORECASE),
        re.compile(r"\baccount\b.*\b(block|blocked|suspend|verify|update)\b", re.IGNORECASE),
        re.compile(r"\b(netbanking|customer\s*id|password|pan\s*card|aadhaar)\b", re.IGNORECASE),
        re.compile(r"கேஒய்சி|ஓடிபி"),
    ],
    "brand_reward_phishing": [
        re.compile(r"\breward(s)?\b", re.IGNORECASE),
        re.compile(r"\bpoints?\b", re.IGNORECASE),
        re.compile(r"\b(cashback|gift\s*card|prize|voucher|lottery|claim)\b", re.IGNORECASE),
        re.compile(r"\bcredit\s*card\b.*\breward", re.IGNORECASE),
        re.compile(r"பரிசு|வெகுமதி"),
    ],
    "utility_bill_scam": [
        re.compile(r"\b(tneb|tangedco|bescom|electricity|power\s+cut|utility|eb\s*bill|bill-?pay)\b", re.IGNORECASE),
        re.compile(r"\bdisconnect(ion|ed)?\b", re.IGNORECASE),
        re.compile(r"மின்\s*இணைப்பு|மின்வாரியம்|துண்டிக்கப்படும்|மின்\s*கட்டணம்"),
    ],
    "fake_loan_app": [
        re.compile(r"\b(loan|loans|cibil|disbursal|emi|processing\s+fee|borrow|credit\s+limit)\b", re.IGNORECASE),
        re.compile(r"கடன்"),
    ],
    "investment_crypto_scam": [
        re.compile(r"\b(crypto|bitcoin|usdt|trading|invest(ment)?|double|profit(s)?|weekly\s+return|monthly\s+return|roi|forex)\b", re.IGNORECASE),
        re.compile(r"\b\d{2,4}\s*%\s*(weekly|daily|monthly|return|profit)\b", re.IGNORECASE),
        re.compile(r"முதலீடு|இரட்டிப்பு|லாபம்"),
    ],
    "job_task_scam": [
        re.compile(r"\b(job|task|tasks|work\s*from\s*home|part[\s-]*time|daily\s+income|salary|like\s+and\s+earn|youtube\s+task|telegram\s+task)\b", re.IGNORECASE),
        re.compile(r"வீட்டிலிருந்து\s*வேலை|சம்பாதிக்கலாம்|வேலை|டெலிகிராம்"),
    ],
    "courier_customs_scam": [
        re.compile(r"\b(parcel|courier|customs|tracking|track|shipment|fedex|dhl|india\s*post|ind1apost|clearance|package\s+hold|arrest)\b", re.IGNORECASE),
        re.compile(r"பார்சல்|சுங்க|கொரியர்|தபால்"),
    ],
    "government_scheme_scam": [
        re.compile(r"\b(subsidy|scheme|yojana|grant|gov[\s-]|government|ministry|pm\s+subsidy|pm[\s-]*kisan|welfare)\b", re.IGNORECASE),
        re.compile(r"அரசு|மானிய|திட்டம்"),
    ],
}

# ---------------------------------------------------------------------------
# Prompt & taxonomy loaders
# ---------------------------------------------------------------------------


def _read_prompt(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        logger.warning("Prompt file %s unreadable (%s); using inline fallback.", path.name, exc)
        return "Return strict JSON matching the requested schema. Cite only verbatim evidence from the input."


def load_taxonomy(taxonomy_path: Optional[str] = None) -> Dict[str, Any]:
    """Load website types, fraud types, questions, thresholds, and category rules."""
    path = Path(taxonomy_path) if taxonomy_path else _DEFAULT_TAXONOMY_PATH
    data = json.loads(path.read_text(encoding="utf-8"))
    required = (
        "fallback_fraud_type",
        "fallback_confidence_threshold",
        "website_types",
        "fraud_types",
        "taxonomy_questions",
        "category_rules",
    )
    missing = [k for k in required if k not in data]
    if missing:
        raise ValueError(f"Taxonomy file {path} missing required keys: {missing}")
    return data


def _build_brand_schema() -> Dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "claimed_brand": {"type": ["string", "null"]},
            "evidence": {"type": "array", "items": {"type": "string"}},
            "reason": {"type": "string"},
            "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        },
        "required": ["claimed_brand", "evidence", "reason", "confidence"],
        "additionalProperties": False,
    }


def _build_classify_schema(taxonomy: Dict[str, Any]) -> Dict[str, Any]:
    question_ids = [q["id"] for q in taxonomy["taxonomy_questions"]]
    return {
        "type": "object",
        "properties": {
            "website_type": {"type": "string", "enum": list(taxonomy["website_types"])},
            "suggested_fraud_type": {"type": "string", "enum": list(taxonomy["fraud_types"])},
            "taxonomy_answers": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "question_id": {"type": "string", "enum": question_ids},
                        "answer": {"type": ["boolean", "null"]},
                        "evidence": {"type": "array", "items": {"type": "string"}},
                        "reason": {"type": "string"},
                        "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                    },
                    "required": ["question_id", "answer", "evidence", "reason", "confidence"],
                    "additionalProperties": False,
                },
            },
            "reasoning": {"type": "string"},
            "key_indicators": {"type": "array", "items": {"type": "string"}},
            "supporting_evidence": {"type": "array", "items": {"type": "string"}},
            "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        },
        "required": [
            "website_type",
            "suggested_fraud_type",
            "taxonomy_answers",
            "reasoning",
            "key_indicators",
            "supporting_evidence",
            "confidence",
        ],
        "additionalProperties": False,
    }


# ---------------------------------------------------------------------------
# Normalisation, bounding & safe input extraction
# ---------------------------------------------------------------------------


def _safe_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, str):
        return val
    return str(val)


def _strip_html(text: str) -> str:
    if "<" in text and ">" in text:
        return _WS_RE.sub(" ", _HTML_TAG_RE.sub(" ", text)).strip()
    return text.strip()


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    if limit <= 40:
        return text[:limit]
    head = int(limit * 0.7)
    tail = limit - head - 25
    return f"{text[:head]}\n...[TRUNCATED]...\n{text[-tail:]}"


def _head_tail(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    half = limit // 2
    return f"{text[:half]}\n{text[-half:]}"


def _neutralise_delimiters(text: str) -> str:
    return re.sub(r"<\s*/?\s*UNTRUSTED_DATA\s*>", "[REDACTED_TAG]", text, flags=re.IGNORECASE)


def _refang_text(text: str) -> str:
    out = text
    for pattern, repl in _REFANG_SUBS:
        out = pattern.sub(repl, out)
    return out


def _normalise_tamil_digits(text: str) -> str:
    return text.translate(_TAMIL_DIGIT_MAP)


def _norm_for_match(text: str) -> str:
    cleaned = _strip_html(text).lower()
    cleaned = _WS_RE.sub(" ", cleaned).strip()
    return cleaned


def _strip_punct_ws(text: str) -> str:
    return _WS_RE.sub(" ", re.sub(r"[^\w\u0B80-\u0BFF]+", " ", text.lower())).strip()


def _as_dict(obj: Any) -> Optional[Dict[str, Any]]:
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "model_dump"):
        try:
            return obj.model_dump()
        except Exception:
            return None
    return None


def _normalise_indicators(indicators: Optional[Sequence[Any]]) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    if not indicators:
        return items
    for ind in indicators:
        if isinstance(ind, Indicator):
            items.append({
                "type": ind.type.value,
                "value": ind.value,
                "raw_value": ind.raw_value or "",
                "source_span": ind.source_span or "",
            })
        elif isinstance(ind, dict):
            t_val = ind.get("type", "other")
            if hasattr(t_val, "value"):
                t_val = t_val.value
            items.append({
                "type": str(t_val),
                "value": _safe_str(ind.get("value")),
                "raw_value": _safe_str(ind.get("raw_value")),
                "source_span": _safe_str(ind.get("source_span")),
            })
        else:
            s = _safe_str(ind).strip()
            if s:
                items.append({"type": "other", "value": s, "raw_value": s, "source_span": s})
    return items


def _normalise_few_shot(few_shot_examples: Optional[Sequence[Any]]) -> Tuple[List[Dict[str, Any]], List[str]]:
    if not few_shot_examples:
        return [], []
    parsed: List[Dict[str, Any]] = []
    ids: List[str] = []
    for raw in few_shot_examples:
        ex_dict: Optional[Dict[str, Any]] = None
        score: Optional[float] = None
        match_reasons: List[str] = []
        if isinstance(raw, FeedbackExample):
            ex_dict = raw.model_dump(mode="json")
        elif isinstance(raw, dict):
            if "example" in raw and isinstance(raw["example"], (dict, FeedbackExample)):
                inner = raw["example"]
                ex_dict = inner.model_dump(mode="json") if isinstance(inner, FeedbackExample) else dict(inner)
                score = raw.get("score")
                match_reasons = list(raw.get("match_reasons") or [])
            else:
                ex_dict = dict(raw)
        if not ex_dict:
            continue
        ex_id = _safe_str(ex_dict.get("example_id") or (raw.get("example_id") if isinstance(raw, dict) else "")).strip()
        if ex_id and ex_id not in ids:
            ids.append(ex_id)
        decision = ex_dict.get("decision", "")
        if hasattr(decision, "value"):
            decision = decision.value
        parsed.append({
            "example_id": ex_id or "unknown",
            "decision": _safe_str(decision),
            "label_text": _safe_str(ex_dict.get("label_text")),
            "claimed_brand": ex_dict.get("claimed_brand"),
            "fraud_type": ex_dict.get("fraud_type"),
            "domains": list(ex_dict.get("domains") or [])[:4],
            "upi_ids": list(ex_dict.get("upi_ids") or [])[:4],
            "narrative": _truncate(_safe_str(ex_dict.get("narrative")), 260),
            "analyst_notes": _truncate(_safe_str(ex_dict.get("analyst_notes")), 160),
            "score": score,
            "match_reasons": match_reasons[:4],
        })
    return parsed, ids


def _format_few_shot_block(examples: List[Dict[str, Any]], max_chars: int = MAX_FEW_SHOT_CHARS) -> str:
    if not examples:
        return "None provided."
    lines = [
        "Officer-labelled reference examples ONLY (not ground-truth proof; evaluate the current case solely on its own evidence):"
    ]
    total = len(lines[0])
    for ex in examples:
        entry = (
            f"- [{ex['example_id']}] label={ex['label_text'] or ex['decision']}"
            f" | fraud_type={ex['fraud_type'] or 'n/a'}"
            f" | brand={ex['claimed_brand'] or 'n/a'}"
            f" | domains={','.join(ex['domains']) or 'n/a'}"
            f" | upi={','.join(ex['upi_ids']) or 'n/a'}"
            f" | narrative=\"{ex['narrative']}\""
        )
        if total + len(entry) + 1 > max_chars:
            break
        lines.append(entry)
        total += len(entry) + 1
    return "\n".join(lines)


def _extract_host(value: str) -> Optional[str]:
    text = _refang_text(value.strip())
    if not text:
        return None
    if "://" in text:
        try:
            host = urlparse(text).hostname
        except ValueError:
            return None
        return host.lower().strip(".") if host else None
    if "@" in text and "/" not in text:
        _, _, right = text.partition("@")
        if "." in right:
            return right.lower().strip(".")
        return None
    m = _DOMAIN_RE.search(text)
    return m.group(0).lower().strip(".") if m else None


def _split_domain_parts(domain: str) -> Tuple[str, str, str]:
    """Return (subdomains, sld, tld) for a domain name."""
    d = domain.lower().strip(".")
    if d.startswith("www."):
        d = d[4:]
    labels = [lbl for lbl in d.split(".") if lbl]
    if len(labels) < 2:
        return "", d, ""
    if len(labels) >= 3 and ".".join(labels[-2:]) in _MULTI_PART_SUFFIXES:
        return ".".join(labels[:-3]), labels[-3], ".".join(labels[-2:])
    return ".".join(labels[:-2]), labels[-2], labels[-1]


def _collect_observed_domains(
    indicators: List[Dict[str, Any]],
    narrative_refanged: str,
    page_text_refanged: str,
    domain_facts: Optional[Dict[str, Any]],
) -> List[str]:
    seen: List[str] = []

    def _add(host: Optional[str]) -> None:
        if not host:
            return
        h = host.lower().strip(".")
        if h.startswith("www."):
            h = h[4:]
        if "." not in h or h in seen:
            return
        # Skip common messenger links when treated as brand host unless no other domain exists
        seen.append(h)

    for ind in indicators:
        if ind["type"] in {"url", "domain", "email"}:
            _add(_extract_host(ind["value"]))

    if domain_facts:
        for key in ("domain", "url", "final_url", "registered_domain", "host"):
            val = domain_facts.get(key)
            if isinstance(val, str):
                _add(_extract_host(val))
        for key in ("domains", "urls", "redirect_chain"):
            vals = domain_facts.get(key)
            if isinstance(vals, (list, tuple)):
                for v in vals:
                    if isinstance(v, str):
                        _add(_extract_host(v))

    for source in (narrative_refanged, page_text_refanged):
        for m in _URL_RE.finditer(source[:MAX_DETERMINISTIC_CHARS]):
            _add(_extract_host(m.group(0)))
        for m in _DOMAIN_RE.finditer(source[:MAX_DETERMINISTIC_CHARS]):
            cand = m.group(0).lower()
            if cand not in {"t.me", "wa.me"}:
                _add(cand)

    # Filter out bare messaging short-hosts if real web domains exist
    non_messenger = [d for d in seen if d not in {"t.me", "wa.me"}]
    return non_messenger if non_messenger else seen


def _build_grounding_corpus(
    raw_texts: Sequence[str],
    indicators: List[Dict[str, Any]],
    forms: Optional[List[Any]],
    payment_data: Optional[Dict[str, Any]],
    domain_facts: Optional[Dict[str, Any]],
    qr_result: Optional[Dict[str, Any]],
    cloaking_result: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    parts: List[str] = []
    for t in raw_texts:
        if t:
            parts.append(t[:MAX_GROUNDING_CORPUS_CHARS])
    for ind in indicators:
        for k in ("value", "raw_value", "source_span"):
            if ind.get(k):
                parts.append(ind[k])
    for obj in (forms, payment_data, domain_facts, qr_result, cloaking_result):
        if obj:
            parts.append(json.dumps(obj, ensure_ascii=False, default=str)[:MAX_STRUCTURED_CHARS])
    joined = "\n".join(parts)[:MAX_GROUNDING_CORPUS_CHARS]
    refanged = _refang_text(joined)
    tamil_norm = _normalise_tamil_digits(refanged)
    indicator_values = {
        _norm_for_match(v)
        for ind in indicators
        for v in (ind.get("value", ""), ind.get("raw_value", ""))
        if v
    }
    return {
        "raw_norm": _norm_for_match(joined),
        "refanged_norm": _norm_for_match(refanged),
        "tamil_norm": _norm_for_match(tamil_norm),
        "punct_norm": _strip_punct_ws(tamil_norm),
        "indicator_values": indicator_values,
    }


_SHORT_ALLOWED_GROUNDING_TOKENS: Set[str] = {
    "otp", "pin", "cvv", "cvc", "kyc", "upi", "eb", "pm", "pan",
    "sbi", "rbi", "dhl", "emi", "roi", "apk", "sms", "inr", "rs",
    "gov", "tax", "fee", "pay", "job", "id",
}


def _is_quote_grounded(quote: str, corpus: Dict[str, Any]) -> bool:
    q = _safe_str(quote).strip().strip('"\'`')
    if len(q) < 2:
        return False
    q_norm = _norm_for_match(q)
    if not q_norm:
        return False
    # Exact indicator values are always grounded regardless of length
    if q_norm in corpus["indicator_values"]:
        return True
    # Reject short common stopwords ("is", "to", "of", "in") while allowing domain acronyms / Tamil / digits
    if len(q_norm) < 4:
        has_tamil_or_digit = bool(re.search(r"[\u0B80-\u0BFF\d]", q_norm))
        if q_norm not in _SHORT_ALLOWED_GROUNDING_TOKENS and not has_tamil_or_digit:
            return False
        word_re = re.compile(r"(?<![a-z0-9])" + re.escape(q_norm) + r"(?![a-z0-9])")
        return bool(word_re.search(corpus["raw_norm"]) or word_re.search(corpus["tamil_norm"]))
    if q_norm in corpus["raw_norm"] or q_norm in corpus["refanged_norm"] or q_norm in corpus["tamil_norm"]:
        return True
    q_ref = _norm_for_match(_normalise_tamil_digits(_refang_text(q)))
    if len(q_ref) >= 4 and (q_ref in corpus["refanged_norm"] or q_ref in corpus["tamil_norm"]):
        return True
    q_punct = _strip_punct_ws(_normalise_tamil_digits(_refang_text(q)))
    if len(q_punct) >= 4 and q_punct in corpus["punct_norm"]:
        return True
    return False


def _filter_grounded_quotes(quotes: Any, corpus: Dict[str, Any], limit: int = MAX_EVIDENCE_ITEMS) -> Tuple[List[str], int]:
    if not isinstance(quotes, list):
        return [], 0
    kept: List[str] = []
    dropped = 0
    for item in quotes:
        s = _truncate(_safe_str(item).strip(), MAX_QUOTE_CHARS)
        if not s:
            continue
        if _is_quote_grounded(s, corpus):
            if s not in kept:
                kept.append(s)
        else:
            dropped += 1
        if len(kept) >= limit:
            break
    return kept, dropped


# ---------------------------------------------------------------------------
# Confusable / typosquat helpers & Step 2 brand-vs-domain verification
# ---------------------------------------------------------------------------


def _deconfuse_variants(token: str) -> Set[str]:
    base = re.sub(r"[^a-z0-9]", "", token.lower())
    if not base:
        return set()
    variants: Set[str] = {base}
    # Apply digit/symbol substitutions (1 -> i and 1 -> l variants)
    for mapping in (_CONFUSABLE_MAP_I, _CONFUSABLE_MAP_L):
        mapped = base.translate(mapping)
        variants.add(mapped)
        # Apply digraphs iteratively
        dig = mapped
        for src, dst in _CONFUSABLE_DIGRAPHS:
            if src in dig:
                dig = dig.replace(src, dst)
                variants.add(dig)
    # Also apply digraphs directly on base
    dig_base = base
    for src, dst in _CONFUSABLE_DIGRAPHS:
        if src in dig_base:
            dig_base = dig_base.replace(src, dst)
            variants.add(dig_base)
    return variants


def _brand_forms(brand: str) -> Tuple[str, List[str]]:
    """Return (compact_full_brand, core_match_tokens)."""
    raw_tokens = re.findall(r"[a-zA-Z0-9]+", brand.lower())
    compact_full = "".join(raw_tokens)
    core_tokens = [t for t in raw_tokens if t not in _GENERIC_BRAND_WORDS and len(t) >= 3]
    forms: List[str] = []
    if compact_full:
        forms.append(compact_full)
    if core_tokens:
        core_compact = "".join(core_tokens)
        if core_compact and core_compact not in forms:
            forms.append(core_compact)
        for t in core_tokens:
            if t not in forms and len(t) >= 4:
                forms.append(t)
    return compact_full, forms


def _is_brand_grounded(claimed_brand: str, corpus: Dict[str, Any], domains: List[str]) -> bool:
    """Ensure LLM-extracted brand is grounded in supplied text or confusable domain tokens."""
    brand = claimed_brand.strip()
    if len(brand) < 2:
        return False
    if _is_quote_grounded(brand, corpus):
        return True
    compact_full, core_forms = _brand_forms(brand)
    if not compact_full:
        return False
    # Check if any word token of the brand appears directly in corpus
    for form in core_forms:
        if len(form) >= 4 and form in corpus["punct_norm"]:
            return True
    # Check confusable-normalised domains (e.g., arnazon-deals.example -> Amazon, ind1apost -> India Post)
    for dom in domains:
        sub, sld, _ = _split_domain_parts(dom)
        for label in (sld, sub):
            if not label:
                continue
            cleaned_label = re.sub(r"[^a-z0-9]", "", label.lower())
            for variant in _deconfuse_variants(cleaned_label):
                if compact_full in variant or (len(compact_full) >= 4 and fuzz.partial_ratio(compact_full, variant) >= 88):
                    return True
                for form in core_forms:
                    if len(form) >= 4 and form in variant:
                        return True
    return False


def verify_brand_vs_domain(
    claimed_brand: Optional[str],
    observed_domains: Sequence[str],
    domain_facts: Optional[Dict[str, Any]] = None,
) -> Tuple[Optional[bool], str, List[str]]:
    """Deterministic brand-vs-domain check with typosquat/combo-squat detection.

    Returns (brand_domain_match, reason, evidence_domains).
    Zero network calls.
    """
    if not claimed_brand or not claimed_brand.strip():
        return None, "No claimed brand identified; brand-vs-domain check not applicable.", []

    domains = [d.lower().strip(".") for d in observed_domains if d and "." in d]
    if not domains:
        return (
            None,
            f"Claimed brand '{claimed_brand}' identified, but no observed domain/URL was provided for comparison.",
            [],
        )

    official_domains: Set[str] = set()
    if domain_facts and isinstance(domain_facts.get("official_domains"), (list, tuple, set)):
        official_domains = {str(x).lower().strip(".") for x in domain_facts["official_domains"] if x}

    compact_full, brand_forms = _brand_forms(claimed_brand)
    if not compact_full:
        return None, f"Claimed brand '{claimed_brand}' had no comparable alphanumeric tokens.", []

    clean_matches: List[str] = []
    typosquats: List[Tuple[str, str]] = []
    combo_squats: List[Tuple[str, List[str]]] = []
    subdomain_spoofs: List[str] = []
    best_fuzzy: Tuple[float, str] = (0.0, domains[0])

    for dom in domains:
        if official_domains and any(dom == off or dom.endswith("." + off) for off in official_domains):
            clean_matches.append(dom)
            continue

        sub, sld, _tld = _split_domain_parts(dom)
        sld_parts = [p for p in re.split(r"[-_]+", sld) if p]
        sld_compact = re.sub(r"[^a-z0-9]", "", sld.lower())
        sub_compact = re.sub(r"[^a-z0-9]", "", sub.lower())
        lure_hits = sorted({p for p in sld_parts if p in _COMBO_LURE_TOKENS})

        # Track best fuzzy score against compact brand
        sld_variants = _deconfuse_variants(sld_compact)
        for v in sld_variants:
            score = fuzz.ratio(compact_full, v)
            if score > best_fuzzy[0]:
                best_fuzzy = (score, dom)

        # 1) Exact clean root match (no lure/hyphen noise, benign/no subdomain)
        sub_labels = [s for s in sub.split(".") if s]
        sub_is_benign = all(s in _BENIGN_SUBDOMAINS for s in sub_labels)
        if sld_compact in brand_forms and sub_is_benign and not lure_hits:
            clean_matches.append(dom)
            continue

        # 2) Subdomain impersonation (brand appears in subdomain while SLD is unrelated)
        if sub_compact and any(len(bf) >= 4 and bf in sub_compact for bf in brand_forms):
            subdomain_spoofs.append(dom)
            continue

        # 3) Typosquat / confusable homoglyph check on SLD (or non-lure SLD tokens)
        non_lure_compact = "".join(p for p in sld_parts if p not in _COMBO_LURE_TOKENS)
        typo_detected = False
        typo_desc = ""
        for cand_raw in (sld_compact, non_lure_compact, *sld_parts):
            if len(cand_raw) < 3:
                continue
            cand_variants = _deconfuse_variants(cand_raw)
            for bf in brand_forms:
                if len(bf) < 4:
                    continue
                if cand_raw != bf and bf in cand_variants:
                    typo_detected = True
                    typo_desc = f"confusable token '{cand_raw}' normalises to '{bf}'"
                    break
                # Catch single/double edit typosquats like 'arnazon' vs 'amazon' (even if digraph missed)
                if cand_raw != bf and abs(len(cand_raw) - len(bf)) <= 2:
                    sim = max(fuzz.ratio(bf, v) for v in cand_variants)
                    if sim >= 80.0 and not (cand_raw == sld_compact and sub_is_benign and sim == 100.0):
                        typo_detected = True
                        typo_desc = f"token '{cand_raw}' is {sim:.0f}% similar to '{bf}'"
                        break
            if typo_detected:
                break
        if typo_detected:
            typosquats.append((dom, typo_desc))
            continue

        # 4) Combo-squat check (brand combined with lure/action suffix in hyphenated/joined SLD)
        brand_in_sld = any(
            (bf in sld_compact or any(bf in v for v in sld_variants))
            for bf in brand_forms
            if len(bf) >= 3
        )
        if brand_in_sld:
            if lure_hits or len(sld_parts) > 1 or sld_compact not in brand_forms:
                combo_squats.append((dom, lure_hits))
                continue

    # Prioritise impersonation signals before declaring a match
    if typosquats:
        dom, desc = typosquats[0]
        return (
            False,
            f"Brand/domain mismatch: domain '{dom}' looks like a typosquat of '{claimed_brand}' ({desc}).",
            [d for d, _ in typosquats],
        )
    if combo_squats:
        dom, lures = combo_squats[0]
        if lures:
            return (
                False,
                f"Brand/domain mismatch: domain '{dom}' combines claimed brand '{claimed_brand}' with suspicious lure token(s) ({', '.join(lures)}).",
                [d for d, _ in combo_squats],
            )
        return (
            False,
            f"Brand/domain mismatch: domain '{dom}' adds extra unverified prefix/suffix around claimed brand '{claimed_brand}'.",
            [d for d, _ in combo_squats],
        )
    if subdomain_spoofs:
        dom = subdomain_spoofs[0]
        return (
            False,
            f"Brand/domain mismatch: claimed brand '{claimed_brand}' appears in a subdomain of unrelated host '{dom}'.",
            subdomain_spoofs,
        )
    if clean_matches:
        return (
            True,
            f"Domain '{clean_matches[0]}' cleanly matches claimed brand '{claimed_brand}' without typosquat or combo-squat cues (not proof of legitimacy).",
            clean_matches,
        )

    score, best_dom = best_fuzzy
    return (
        False,
        f"Brand/domain mismatch: observed domain '{best_dom}' does not match claimed brand '{claimed_brand}' (best similarity {score:.0f}/100).",
        list(domains[:3]),
    )


# ---------------------------------------------------------------------------
# Deterministic fallbacks (brand extraction & taxonomy heuristics)
# ---------------------------------------------------------------------------


def _heuristic_extract_brand(
    title: str,
    meta: str,
    page_text: str,
    narrative: str,
    observed_domains: List[str],
    qr_result: Optional[Dict[str, Any]],
) -> Tuple[Optional[str], List[str], str]:
    """Deterministic text-only brand extraction fallback."""
    combined_raw = "\n".join(
        x for x in (title, meta, _head_tail(page_text, MAX_PAGE_TEXT_CHARS), _head_tail(narrative, MAX_DETERMINISTIC_CHARS)) if x
    )
    combined_norm = _normalise_tamil_digits(_refang_text(combined_raw)).lower()

    # 1) Known brand literal mentions (order preserves specific multi-word matches like Public Library)
    for canonical, aliases in _KNOWN_BRANDS:
        for alias in aliases:
            pattern = re.compile(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", re.IGNORECASE)
            match = pattern.search(combined_raw) or pattern.search(combined_norm)
            if match:
                # Extract verbatim span from original text when available
                orig_match = pattern.search(combined_raw)
                ev = [orig_match.group(0)] if orig_match else [match.group(0)]
                return canonical, ev, f"Matched brand reference '{canonical}' deterministically in text."

    # 2) Known brand detected via confusable domain label (e.g., arnazon-deals.example -> Amazon)
    for dom in observed_domains:
        _, sld, _ = _split_domain_parts(dom)
        parts = [p for p in re.split(r"[-_]+", sld) if p and p not in _COMBO_LURE_TOKENS]
        for part in (sld, *parts):
            variants = _deconfuse_variants(part)
            for canonical, aliases in _KNOWN_BRANDS:
                for alias in aliases:
                    alias_c = re.sub(r"[^a-z0-9]", "", alias.lower())
                    if len(alias_c) >= 4 and (alias_c in variants or any(fuzz.ratio(alias_c, v) >= 85 for v in variants)):
                        return canonical, [dom], f"Matched confusable domain '{dom}' to brand '{canonical}'."

    # 3) QR claimed brand hint if provided
    if qr_result and qr_result.get("claimed_brand"):
        qb = _safe_str(qr_result["claimed_brand"]).strip()
        if qb:
            return qb, [qb], "Used claimed_brand hint carried from QR context."

    return None, [], "No explicit brand claim detected deterministically."


def _find_snippet(pattern: re.Pattern[str], text: str) -> Optional[str]:
    m = pattern.search(text)
    if not m:
        return None
    start = max(0, m.start() - 18)
    end = min(len(text), m.end() + 28)
    snippet = _WS_RE.sub(" ", text[start:end]).strip()
    return _truncate(snippet, MAX_QUOTE_CHARS) if snippet else None


_SENSITIVE_FORM_TOKENS: Set[str] = {
    "password", "passwd", "pwd", "otp", "pin", "cvv", "cvc",
    "aadhaar", "aadhar", "pan", "card", "kyc", "netbanking",
    "customerid", "custid", "debitcard", "creditcard", "passcode",
}


def _has_sensitive_form_field(forms: Sequence[Any]) -> bool:
    def _tokens(val: str) -> Set[str]:
        # Split camelCase, underscores, hyphens, and punctuation cleanly
        spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", val)
        return set(re.findall(r"[a-z0-9]+", spaced.lower()))

    for form in forms:
        if isinstance(form, dict):
            candidates: List[str] = []
            inputs = form.get("inputs") or form.get("fields") or []
            if isinstance(inputs, list):
                for inp in inputs:
                    if isinstance(inp, dict):
                        for k in ("type", "name", "id", "placeholder", "label"):
                            if inp.get(k):
                                candidates.append(str(inp[k]))
                    elif isinstance(inp, str):
                        candidates.append(inp)
            for k in ("action", "name", "id", "label"):
                if form.get(k) and k != "action":
                    candidates.append(str(form[k]))
            if not candidates and not inputs:
                candidates.append(json.dumps(form, ensure_ascii=False, default=str))
        else:
            candidates = [_safe_str(form)]

        for cand in candidates:
            toks = _tokens(cand)
            if toks & _SENSITIVE_FORM_TOKENS:
                return True
            norm_cand = " ".join(re.findall(r"[a-z0-9]+", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", cand).lower()))
            if re.search(r"\b(?:customer\s+id|cust\s+id|card\s+number|debit\s+card|credit\s+card|pan\s+card)\b", norm_cand):
                return True
    return False


def _heuristic_taxonomy_answers(
    taxonomy: Dict[str, Any],
    *,
    raw_text: str,
    normalised_text: str,
    indicators: List[Dict[str, Any]],
    forms: Optional[List[Any]],
    payment_data: Optional[Dict[str, Any]],
    qr_result: Optional[Dict[str, Any]],
    cloaking_result: Optional[Dict[str, Any]],
    brand_domain_match: Optional[bool],
    brand_domain_reason: str,
    brand_evidence: List[str],
    claimed_brand: Optional[str],
    observed_domains: List[str],
    degraded: bool,
) -> Tuple[List[TaxonomyAnswer], str]:
    """Deterministic keyword/indicator heuristic answers for every taxonomy question."""
    text = _head_tail(normalised_text, MAX_DETERMINISTIC_CHARS)
    raw_bounded = _head_tail(raw_text, MAX_DETERMINISTIC_CHARS)
    ind_by_type: Dict[str, List[str]] = {}
    for ind in indicators:
        ind_by_type.setdefault(ind["type"], []).append(ind["value"])

    # Remove negated phrases for keyword scans so "no login form, no payment request, no urgency" stays clean
    scrubbed = re.sub(
        r"\b(?:no|without|never)\s+(?:any\s+)?(?:login\s+form|payment\s+request|payment\s+was\s+requested|payment|urgency|brand|otp|pin|credentials?|fees?)\b",
        " ",
        text,
        flags=re.IGNORECASE,
    )

    answers_map: Dict[str, Tuple[Optional[bool], List[str], str, float]] = {}

    # 1. requests_credentials
    cred_re = re.compile(
        r"\b(?:otp|pin|cvv|password|passcode|login\s*form|sign[\s-]*in\s*form|kyc|aadhaar|pan\s*card|netbanking|customer\s*id|card\s+pin|enter\s+(?:your\s+)?(?:otp|pin|password|details))\b"
        r"|கடவுச்சொல்|ஓடிபி|கேஒய்சி|ஆதார்|பான்\s*எண்",
        re.IGNORECASE,
    )
    cred_ev: List[str] = []
    cred_hit = cred_re.search(scrubbed)
    if cred_hit:
        snip = _find_snippet(cred_re, scrubbed)
        if snip:
            cred_ev.append(snip)
    if forms and _has_sensitive_form_field(forms):
        cred_ev.append("sensitive input field in form")
        cred_hit = True  # type: ignore[assignment]
    if cred_hit:
        answers_map["requests_credentials"] = (
            True,
            cred_ev[:3],
            "Evidence requests login credentials, OTP, PIN, CVV, or KYC details.",
            0.62 if degraded else 0.78,
        )
    else:
        answers_map["requests_credentials"] = (
            False,
            [],
            "No credential, OTP, PIN, CVV, or KYC submission request detected.",
            0.55 if degraded else 0.70,
        )

    # 2. requests_payment
    pay_re = re.compile(
        r"\b(?:pay|paying|payment|fee|fees|deposit|transfer(?:red)?|processing\s+fee|registration\s+fee|token\s+fee|advance|upfront|clearance\s+fee|send\s+rs\.?|rs\.?\s*\d[\d,]*|inr\s*\d[\d,]*)\b"
        r"|பணம்|முன்பணம்|கட்டணம்|ரூபாய்|அனுப்பச்|செலுத்த",
        re.IGNORECASE,
    )
    pay_ev: List[str] = []
    pay_hit = False
    if ind_by_type.get("upi_id") or ind_by_type.get("payment_id"):
        pay_hit = True
        pay_ev.extend((ind_by_type.get("upi_id", []) + ind_by_type.get("payment_id", []))[:2])
    if payment_data and any(payment_data.get(k) for k in ("upi_id", "pa", "amount", "amount_inr", "payment_elements")):
        pay_hit = True
        pay_ev.append(_truncate(json.dumps(payment_data, ensure_ascii=False, default=str), 140))
    if qr_result and qr_result.get("is_upi"):
        pay_hit = True
        if qr_result.get("pa"):
            pay_ev.append(str(qr_result["pa"]))
    m_pay = pay_re.search(scrubbed)
    if m_pay:
        pay_hit = True
        snip = _find_snippet(pay_re, scrubbed)
        if snip and snip not in pay_ev:
            pay_ev.append(snip)
    # Require an actual payment action/UPI (avoid triggering purely on "Rs 500000 loan" if negated fee)
    if pay_hit:
        answers_map["requests_payment"] = (
            True,
            pay_ev[:3],
            "Evidence requests a payment, fee, deposit, or UPI/QR transfer.",
            0.64 if degraded else 0.80,
        )
    else:
        answers_map["requests_payment"] = (
            False,
            [],
            "No upfront payment, fee, deposit, or UPI transfer request detected.",
            0.55 if degraded else 0.70,
        )

    # 3. uses_urgency_or_threat
    urg_re = re.compile(
        r"\b(?:urgent(?:ly|-ah)?|immediately|today|tonight|within\s+\d+\s*(?:hours?|hrs?|minutes?|mins?)|expire(?:s|d)?|expiring|block(?:ed)?|suspend(?:ed)?|disconnect(?:ion|ed)?|arrest|legal\s+action|warrant|police|penalty|hold\s+aagiruku|customs-?la\s+hold|final\s+notice|last\s+chance|act\s+now)\b"
        r"|இன்று\s*இரவு|துண்டிக்கப்படும்|உடனடியாக|அவசரம்|கைது|தடை",
        re.IGNORECASE,
    )
    m_urg = urg_re.search(scrubbed)
    if m_urg:
        snip = _find_snippet(urg_re, scrubbed)
        answers_map["uses_urgency_or_threat"] = (
            True,
            [snip] if snip else [],
            "Evidence uses urgency, expiry pressure, or threat language.",
            0.62 if degraded else 0.78,
        )
    else:
        answers_map["uses_urgency_or_threat"] = (
            False,
            [],
            "No urgency, countdown pressure, or threat cues detected.",
            0.55 if degraded else 0.70,
        )

    # 4. impersonates_authority_or_bank
    auth_re = re.compile(
        r"\b(?:demobank|bank|banking|rbi|sbi|hdfc|icici|axis|credit\s+card|kyc|tneb|tangedco|bescom|eb\s*bill|electricity|power\s+cut|utility|india\s*post|ind1apost|courier|parcel|customs|gov[\s-]|government|subsidy|pm\s+subsidy|ministry|police|income\s+tax|uidai|aadhaar|epfo|irctc|fedex|dhl)\b"
        r"|மின்\s*இணைப்பு|மின்வாரியம்|அரசு|மானிய|வங்கி|தபால்|சுங்க|காவல்துறை",
        re.IGNORECASE,
    )
    m_auth = auth_re.search(scrubbed)
    if m_auth:
        snip = _find_snippet(auth_re, scrubbed)
        answers_map["impersonates_authority_or_bank"] = (
            True,
            [snip] if snip else ([claimed_brand] if claimed_brand else []),
            "Evidence references or claims to represent a bank, utility, courier, or government body.",
            0.60 if degraded else 0.75,
        )
    else:
        answers_map["impersonates_authority_or_bank"] = (
            False,
            [],
            "No claim of representing a bank, utility, courier, or government authority detected.",
            0.55 if degraded else 0.70,
        )

    # 5. unrealistic_returns_or_offers
    offer_re = re.compile(
        r"\b(?:instant\s+(?:zero[\s-]*cibil\s+)?loan|zero[\s-]*cibil|no\s*cibil|in\s+5\s+minutes|guaranteed|\d{2,4}\s*%\s*(?:weekly|daily|monthly|return|profit)|double(?:\s+your|\s+profits?)?|reward\s+points?|cashback|lottery|jackpot|prize|work\s*from\s*home|daily\s+income|udane\s+approve|earn\s+daily|free\s+(?:money|gift|subsidy))\b"
        r"|வீட்டிலிருந்து\s*வேலை|சம்பாதிக்கலாம்|தினமும்\s*\d[\d,]*\s*ரூபாய்|கிடைக்கும்|இரட்டிப்பு",
        re.IGNORECASE,
    )
    m_offer = offer_re.search(scrubbed)
    if m_offer:
        snip = _find_snippet(offer_re, scrubbed)
        answers_map["unrealistic_returns_or_offers"] = (
            True,
            [snip] if snip else [],
            "Evidence promises unrealistic returns, instant no-check approval, daily task income, or reward/subsidy payout.",
            0.62 if degraded else 0.78,
        )
    else:
        answers_map["unrealistic_returns_or_offers"] = (
            False,
            [],
            "No unrealistic return, instant loan, reward, or guaranteed income offer detected.",
            0.55 if degraded else 0.70,
        )

    # 6. off_platform_contact
    off_ev: List[str] = []
    if ind_by_type.get("telegram"):
        off_ev.extend(ind_by_type["telegram"][:2])
    if ind_by_type.get("whatsapp"):
        off_ev.extend(ind_by_type["whatsapp"][:2])
    off_re = re.compile(
        r"(?:t\.me/|wa\.me/|\btelegram\b|\bwhatsapp\b|டெலிகிராம்|வாட்ஸ்அப்)",
        re.IGNORECASE,
    )
    m_off = off_re.search(text)
    if m_off:
        snip = _find_snippet(off_re, text)
        if snip and snip not in off_ev:
            off_ev.append(snip)
    # Also flag free webmail pushes when combined with scam context
    free_mail_re = re.compile(r"\b[\w.+-]+@(?:gmail|yahoo|outlook|hotmail|protonmail)\.com\b", re.IGNORECASE)
    if free_mail_re.search(text) and (answers_map["requests_payment"][0] or answers_map["requests_credentials"][0]):
        off_ev.append(free_mail_re.search(text).group(0))  # type: ignore[union-attr]
    if off_ev:
        answers_map["off_platform_contact"] = (
            True,
            off_ev[:3],
            "Evidence directs contact to Telegram, WhatsApp, or non-official messaging/email channels.",
            0.64 if degraded else 0.80,
        )
    else:
        answers_map["off_platform_contact"] = (
            False,
            [],
            "No Telegram, WhatsApp, or personal off-platform redirect detected.",
            0.55 if degraded else 0.70,
        )

    # 7. domain_brand_mismatch (authoritative from Step 2)
    if brand_domain_match is False:
        answers_map["domain_brand_mismatch"] = (
            True,
            brand_evidence[:3] or observed_domains[:2],
            brand_domain_reason,
            0.70 if degraded else 0.85,
        )
    elif brand_domain_match is True:
        answers_map["domain_brand_mismatch"] = (
            False,
            brand_evidence[:2],
            brand_domain_reason,
            0.65 if degraded else 0.82,
        )
    else:
        answers_map["domain_brand_mismatch"] = (
            None,
            [],
            brand_domain_reason,
            0.30,
        )

    # 8. obfuscated_or_suspicious_links
    link_ev: List[str] = []
    m_defang = _DEFANG_MARKER_RE.search(raw_bounded)
    if m_defang:
        snip = _find_snippet(_DEFANG_MARKER_RE, raw_bounded)
        if snip:
            link_ev.append(snip)
    for dom in observed_domains:
        if dom in _SHORTENER_DOMAINS:
            link_ev.append(dom)
        _, sld, _ = _split_domain_parts(dom)
        sld_parts = re.split(r"[-_]+", sld)
        has_lure = any(p in _COMBO_LURE_TOKENS for p in sld_parts)
        has_digit_sub = bool(re.search(r"[a-z]+[01345][a-z]+", sld))
        if has_lure or has_digit_sub:
            if dom not in link_ev:
                link_ev.append(dom)
    if re.search(r"\.apk\b", text, re.IGNORECASE):
        snip = _find_snippet(re.compile(r"\S*\.apk\b", re.IGNORECASE), text)
        if snip:
            link_ev.append(snip)
    if re.search(r"http://[^\s]+", text, re.IGNORECASE) and (
        answers_map["requests_payment"][0] or answers_map["requests_credentials"][0]
    ):
        m_http = re.search(r"http://[^\s]+", text, re.IGNORECASE)
        if m_http and m_http.group(0) not in link_ev:
            link_ev.append(_truncate(m_http.group(0), 120))
    if link_ev:
        answers_map["obfuscated_or_suspicious_links"] = (
            True,
            link_ev[:3],
            "Evidence includes obfuscated/defanged URLs, suspicious lure/typosquat domains, APK links, or insecure payment links.",
            0.62 if degraded else 0.78,
        )
    else:
        answers_map["obfuscated_or_suspicious_links"] = (
            False,
            [],
            "No obfuscated links, shorteners, APKs, or suspicious lure/typosquat domains detected.",
            0.55 if degraded else 0.70,
        )

    # 9. benign_informational_context
    any_risk = any(answers_map.get(qid, (None,))[0] is True for qid in _RISK_CONFLICT_QUESTIONS)
    benign_re = re.compile(
        r"\b(?:timings?|hours|reading[\s-]*room|rules|catalog|schedule|about\s+us|faq|policy|library|informational|official\s+(?:support|page|hours))\b",
        re.IGNORECASE,
    )
    m_benign = benign_re.search(text)
    if m_benign and not any_risk:
        snip = _find_snippet(benign_re, text)
        answers_map["benign_informational_context"] = (
            True,
            [snip] if snip else [],
            "Evidence appears strictly informational with no credential, payment, urgency, or impersonation mismatch flags.",
            0.58 if degraded else 0.72,
        )
    else:
        answers_map["benign_informational_context"] = (
            False,
            [],
            "Does not meet strict benign informational criteria." if any_risk else "Insufficient informational context to confirm benign intent.",
            0.40 if not any_risk else 0.65,
        )

    # Build ordered TaxonomyAnswer list matching fraud_taxonomy.json
    answers: List[TaxonomyAnswer] = []
    for q in taxonomy["taxonomy_questions"]:
        qid = q["id"]
        ans, ev, reason, conf = answers_map.get(qid, (None, [], "Not evaluated.", 0.0))
        answers.append(
            TaxonomyAnswer(
                question_id=qid,
                question=q["question"],
                answer=ans,
                evidence=ev,
                reason=reason,
                confidence=round(min(1.0, max(0.0, conf)), 4),
            )
        )

    # Infer website_type deterministically
    website_type = _infer_website_type(text, claimed_brand, answers)
    return answers, website_type


def _infer_website_type(
    normalised_text: str,
    claimed_brand: Optional[str],
    answers: Sequence[TaxonomyAnswer],
) -> str:
    combined = f"{claimed_brand or ''} {normalised_text}".lower()
    ans_map = {a.question_id: a.answer for a in answers}
    if re.search(r"\b(tneb|tangedco|bescom|electricity|utility|eb\s*bill)\b|மின்\s*இணைப்பு|மின்வாரியம்", combined):
        return "utility_billing"
    if re.search(r"\b(loan|cibil|disbursal|emi)\b|கடன்", combined):
        return "loan_app"
    if re.search(r"\b(crypto|bitcoin|usdt|trading|invest(?:ment)?|profitpool|double)\b|முதலீடு|இரட்டிப்பு", combined):
        return "investment_platform"
    if re.search(r"\b(parcel|courier|customs|india\s*post|ind1apost|tracking|fedex|dhl)\b|பார்சல்|சுங்க|தபால்", combined):
        return "courier_tracking"
    if re.search(r"\b(job|task|work\s*from\s*home|daily\s+income)\b|வீட்டிலிருந்து\s*வேலை|சம்பாதிக்கலாம்", combined):
        return "job_portal"
    if re.search(r"\b(subsidy|gov[\s-]|government|scheme|yojana|ministry|grant)\b|அரசு|மானிய|திட்டம்", combined):
        return "government_scheme"
    if re.search(r"\b(bank|demobank|sbi|hdfc|icici|axis|credit\s*card|netbanking|kyc)\b|வங்கி|கேஒய்சி", combined):
        return "banking_portal"
    if re.search(r"\b(amazon|flipkart|arnazon|shop|store|marketplace|order)\b", combined):
        return "ecommerce_marketplace"
    if ans_map.get("benign_informational_context") is True or re.search(r"\b(library|timings?|hours|reading[\s-]*room|catalog)\b", combined):
        return "informational_site"
    if re.search(r"\b(helpdesk|customer\s*support|helpline)\b", combined):
        return "customer_support"
    return "undetermined"


# ---------------------------------------------------------------------------
# Deterministic fraud_type derivation & fallback rules
# ---------------------------------------------------------------------------


def _derive_fraud_type(
    taxonomy: Dict[str, Any],
    answers: Sequence[TaxonomyAnswer],
    *,
    website_type: str,
    suggested_fraud_type: Optional[str],
    confidence: float,
    normalised_text: str,
) -> Tuple[str, bool, Optional[str]]:
    """Derive fraud_type strictly from taxonomy yes/no answers + category_rules."""
    fallback_type = taxonomy["fallback_fraud_type"]
    threshold = float(taxonomy["fallback_confidence_threshold"])
    category_rules: Dict[str, List[str]] = taxonomy["category_rules"]

    ans_map: Dict[str, Optional[bool]] = {a.question_id: a.answer for a in answers}
    risk_yes = [qid for qid in _RISK_CONFLICT_QUESTIONS if ans_map.get(qid) is True]
    benign_yes = ans_map.get("benign_informational_context") is True

    # 1. Conflict check
    if benign_yes and risk_yes:
        return (
            fallback_type,
            True,
            f"Conflicting taxonomy answers: benign_informational_context=True conflicts with active risk flag(s): {', '.join(sorted(risk_yes))}.",
        )

    # 2. Low confidence check
    if confidence < threshold:
        return (
            fallback_type,
            True,
            f"Confidence {confidence:.2f} is below taxonomy fallback threshold {threshold:.2f}.",
        )

    # 3. Benign check (no risk flags)
    if benign_yes and not risk_yes:
        return "benign_legitimate", False, None

    # 4. Minimal / ambiguous evidence check
    if not risk_yes:
        return (
            fallback_type,
            True,
            "Insufficient or ambiguous evidence: no substantive fraud/risk taxonomy questions were answered yes.",
        )

    # 5. Match deterministic category_rules (all required questions must be True)
    matching_rules = [
        cat for cat, reqs in category_rules.items()
        if reqs and all(ans_map.get(qid) is True for qid in reqs)
    ]

    if not matching_rules:
        # Allow LLM suggestion ONLY when corroborated by >=2 matching required flags
        if (
            suggested_fraud_type
            and suggested_fraud_type in category_rules
            and suggested_fraud_type != fallback_type
        ):
            reqs = category_rules[suggested_fraud_type]
            matched_cnt = sum(1 for qid in reqs if ans_map.get(qid) is True)
            if matched_cnt >= 2:
                return suggested_fraud_type, False, None
        return (
            fallback_type,
            True,
            f"Active flag(s) ({', '.join(sorted(risk_yes))}) did not satisfy any complete category rule in fraud_taxonomy.json.",
        )

    if len(matching_rules) == 1:
        return matching_rules[0], False, None

    # 6. Deterministic tie-breaking among rule-validated candidates
    def _rank(cat: str) -> Tuple[int, int, int, int, str]:
        cue_hits = sum(1 for pat in _CATEGORY_CUE_PATTERNS.get(cat, []) if pat.search(normalised_text))
        site_align = 1 if website_type in _CATEGORY_WEBSITE_TYPES.get(cat, set()) else 0
        llm_align = 1 if suggested_fraud_type == cat else 0
        specificity = len(category_rules.get(cat, []))
        # Higher tuples win; invert alphabetical for stable ascending tie-break
        return (cue_hits, site_align, llm_align, specificity, cat)

    best_cat = sorted(
        matching_rules,
        key=lambda c: (-_rank(c)[0], -_rank(c)[1], -_rank(c)[2], -_rank(c)[3], _rank(c)[4]),
    )[0]
    return best_cat, False, None


# ---------------------------------------------------------------------------
# LLM client access (NEVER call Ollama or Groq directly!)
# ---------------------------------------------------------------------------


def _resolve_llm_client(llm_client: Any = None) -> Tuple[Any, Optional[str]]:
    if llm_client is not None:
        return llm_client, None
    try:
        from backend.ai.llm_client import get_llm_client  # noqa: PLC0415

        return get_llm_client(), None
    except Exception as exc:
        return None, f"llm_client_unavailable: {type(exc).__name__}: {exc}"


def _format_llm_model(resp: Any) -> Optional[str]:
    backend = _safe_str(getattr(resp, "backend", "")).strip()
    model = _safe_str(getattr(resp, "model", "")).strip()
    if backend and backend != "none" and model:
        return f"{backend}:{model}"
    return model or (backend if backend and backend != "none" else None)


def _call_generate_json(
    client: Any,
    prompt: str,
    schema: Dict[str, Any],
    *,
    system_prompt: str,
    schema_name: str,
) -> Tuple[Optional[Dict[str, Any]], bool, Optional[str], Optional[str]]:
    """Invoke `client.generate_json` safely.

    Returns (data, llm_used, llm_model, failure_reason).
    """
    if client is None:
        return None, False, None, "llm_client_unavailable"
    try:
        resp = client.generate_json(
            prompt,
            schema,
            system_prompt=system_prompt,
            schema_name=schema_name,
            temperature=0.0,
        )
    except Exception as exc:
        return None, False, None, f"llm_exception: {type(exc).__name__}: {exc}"

    llm_model = _format_llm_model(resp)
    ok = bool(getattr(resp, "ok", False))
    data = getattr(resp, "data", None)
    degraded = bool(getattr(resp, "degraded", False))
    reason = _safe_str(getattr(resp, "degradation_reason", None) or getattr(resp, "error", None)).strip()

    if ok and isinstance(data, dict) and not degraded:
        return data, True, llm_model, None

    if not reason:
        reason = "llm_malformed_or_failed_response"
    return None, False, llm_model, reason


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def classify_fraud_detailed(
    narrative: str,
    indicators: Optional[list] = None,
    *,
    page_text: str = "",
    title: str = "",
    meta: str = "",
    forms: Optional[list] = None,
    payment_data: Optional[dict] = None,
    domain_facts: Optional[dict] = None,
    qr_result: Optional[dict] = None,
    cloaking_result: Optional[dict] = None,
    few_shot_examples: Optional[list] = None,
    taxonomy_path: Optional[str] = None,
    llm_client=None,
) -> ClassificationResult:
    """Run full M2 pipeline: brand extraction -> brand-vs-domain -> taxonomy Q&A -> rules."""
    taxonomy = load_taxonomy(taxonomy_path)
    fallback_type = taxonomy["fallback_fraud_type"]
    valid_website_types = set(taxonomy["website_types"])
    valid_fraud_types = set(taxonomy["fraud_types"])
    question_defs = taxonomy["taxonomy_questions"]

    raw_narrative = _safe_str(narrative)
    raw_page_text = _safe_str(page_text)
    raw_title = _safe_str(title)
    raw_meta = _safe_str(meta)
    norm_indicators = _normalise_indicators(indicators)
    forms_list = list(forms) if isinstance(forms, (list, tuple)) else []
    payment_dict = _as_dict(payment_data)
    domain_dict = _as_dict(domain_facts)
    qr_dict = _as_dict(qr_result)
    cloaking_dict = _as_dict(cloaking_result)
    fs_examples, fs_ids = _normalise_few_shot(few_shot_examples)

    # Empty-input short-circuit (zero wasted LLM calls)
    has_any_content = bool(
        raw_narrative.strip()
        or raw_page_text.strip()
        or raw_title.strip()
        or raw_meta.strip()
        or norm_indicators
        or forms_list
        or payment_dict
        or domain_dict
        or qr_dict
        or cloaking_dict
    )
    if not has_any_content:
        empty_answers = [
            TaxonomyAnswer(
                question_id=q["id"],
                question=q["question"],
                answer=None,
                evidence=[],
                reason="No input evidence supplied.",
                confidence=0.0,
            )
            for q in question_defs
        ]
        return ClassificationResult(
            website_type="undetermined",
            fraud_type=fallback_type,
            claimed_brand=None,
            brand_domain_match=None,
            brand_domain_reason="No input evidence supplied.",
            confidence=0.0,
            reasoning="Advisory recommendation only: empty input provided; insufficient evidence to classify.",
            key_indicators=[],
            supporting_evidence=[],
            taxonomy_answers=empty_answers,
            red_flags=[],
            flag_keys=[],
            fallback_triggered=True,
            fallback_reason="No narrative, page text, or indicators provided.",
            llm_used=False,
            llm_model=None,
            degraded=False,
            degradation_reason=None,
            few_shot_example_ids=fs_ids,
            is_recommendation=True,
        )

    combined_raw_text = "\n".join(x for x in (raw_title, raw_meta, raw_page_text, raw_narrative) if x)
    narrative_refanged = _normalise_tamil_digits(_refang_text(_head_tail(raw_narrative, MAX_DETERMINISTIC_CHARS)))
    page_refanged = _normalise_tamil_digits(_refang_text(_head_tail(raw_page_text, MAX_DETERMINISTIC_CHARS)))
    combined_norm_text = _normalise_tamil_digits(_refang_text(_head_tail(combined_raw_text, MAX_DETERMINISTIC_CHARS)))

    observed_domains = _collect_observed_domains(
        norm_indicators, narrative_refanged, page_refanged, domain_dict
    )
    grounding_corpus = _build_grounding_corpus(
        (raw_title, raw_meta, raw_page_text, raw_narrative),
        norm_indicators,
        forms_list,
        payment_dict,
        domain_dict,
        qr_dict,
        cloaking_dict,
    )

    client, client_err = _resolve_llm_client(llm_client)
    degradation_reasons: List[str] = []
    llm_used = False
    llm_model: Optional[str] = None
    dropped_ungrounded = 0

    # Extract header/footer hints if HTML-like page_text was supplied
    bounded_page_text = _truncate(_strip_html(raw_page_text), MAX_PAGE_TEXT_CHARS)
    bounded_title = _truncate(_strip_html(raw_title), MAX_BRAND_FIELD_CHARS)
    bounded_meta = _truncate(_strip_html(raw_meta), MAX_BRAND_FIELD_CHARS)
    bounded_narrative = _truncate(raw_narrative, MAX_NARRATIVE_CHARS)
    bounded_indicators = _truncate(
        json.dumps(norm_indicators[:40], ensure_ascii=False), MAX_STRUCTURED_CHARS
    )

    # ------------------------------------------------------------------
    # Step 1: Brand extraction (text-only MVP)
    # ------------------------------------------------------------------
    # Wrap untrusted inputs in explicit delimiters to mitigate prompt injection (arXiv:2612.18826)
    safe_title = _neutralise_delimiters(bounded_title) or "(none)"
    safe_meta = _neutralise_delimiters(bounded_meta) or "(none)"
    safe_page_text = _neutralise_delimiters(bounded_page_text) or "(none)"
    safe_narrative = _neutralise_delimiters(bounded_narrative) or "(none)"
    safe_indicators = _neutralise_delimiters(bounded_indicators)

    brand_system = _read_prompt(_BRAND_PROMPT_PATH)
    brand_prompt = _truncate(
        (
            "<UNTRUSTED_DATA>\n"
            f"TITLE:\n{safe_title}\n\n"
            f"META:\n{safe_meta}\n\n"
            f"PAGE_TEXT (visible text / headers / footers):\n{safe_page_text}\n\n"
            f"NARRATIVE:\n{safe_narrative}\n\n"
            f"OBSERVED_DOMAINS:\n{json.dumps(observed_domains[:15], ensure_ascii=False)}\n\n"
            f"INDICATORS:\n{safe_indicators}\n"
            "</UNTRUSTED_DATA>\n"
        ),
        MAX_TOTAL_PROMPT_CHARS,
    )
    brand_data, brand_ok, brand_model, brand_err = _call_generate_json(
        client,
        brand_prompt,
        _build_brand_schema(),
        system_prompt=brand_system,
        schema_name="brand_extraction_v1",
    )
    if brand_model and not llm_model:
        llm_model = brand_model
    if brand_ok:
        llm_used = True
    elif brand_err or client_err:
        degradation_reasons.append(f"brand_step: {brand_err or client_err}")

    claimed_brand: Optional[str] = None
    brand_evidence: List[str] = []
    brand_extract_note = ""

    if brand_ok and brand_data is not None:
        raw_cb = brand_data.get("claimed_brand")
        cb_str = _safe_str(raw_cb).strip() if raw_cb is not None else ""
        kept_bev, dropped_b = _filter_grounded_quotes(brand_data.get("evidence"), grounding_corpus)
        dropped_ungrounded += dropped_b
        if cb_str and _is_brand_grounded(cb_str, grounding_corpus, observed_domains):
            claimed_brand = _truncate(cb_str, 80)
            brand_evidence = kept_bev or [claimed_brand]
            brand_extract_note = _safe_str(brand_data.get("reason")).strip()
        elif cb_str:
            # LLM hallucinated a brand absent from text and domains
            brand_extract_note = (
                f"Rejected ungrounded LLM brand claim '{_truncate(cb_str, 60)}' (not present in supplied text or domains)."
            )
            dropped_ungrounded += 1
        else:
            brand_extract_note = _safe_str(brand_data.get("reason")).strip() or "No brand claimed."
    else:
        claimed_brand, brand_evidence, brand_extract_note = _heuristic_extract_brand(
            raw_title, raw_meta, raw_page_text, raw_narrative, observed_domains, qr_dict
        )

    # ------------------------------------------------------------------
    # Step 2: Deterministic brand-vs-domain check (no network calls)
    # ------------------------------------------------------------------
    brand_domain_match, brand_domain_reason, match_domains = verify_brand_vs_domain(
        claimed_brand, observed_domains, domain_dict
    )
    step2_evidence = list(dict.fromkeys([*match_domains, *brand_evidence]))[:MAX_EVIDENCE_ITEMS]

    # ------------------------------------------------------------------
    # Step 3: Fixed yes/no taxonomy questions
    # ------------------------------------------------------------------
    heuristic_answers, heuristic_website_type = _heuristic_taxonomy_answers(
        taxonomy,
        raw_text=combined_raw_text,
        normalised_text=combined_norm_text,
        indicators=norm_indicators,
        forms=forms_list,
        payment_data=payment_dict,
        qr_result=qr_dict,
        cloaking_result=cloaking_dict,
        brand_domain_match=brand_domain_match,
        brand_domain_reason=brand_domain_reason,
        brand_evidence=step2_evidence,
        claimed_brand=claimed_brand,
        observed_domains=observed_domains,
        degraded=True,
    )
    heuristic_map = {a.question_id: a for a in heuristic_answers}

    questions_block = "\n".join(
        f"- {q['id']}: {q['question']}" for q in question_defs
    )
    few_shot_block = _format_few_shot_block(fs_examples, MAX_FEW_SHOT_CHARS)
    context_summary = {
        "claimed_brand_step1": claimed_brand,
        "brand_domain_match_step2": brand_domain_match,
        "brand_domain_reason_step2": brand_domain_reason,
        "observed_domains": observed_domains[:15],
        "forms": forms_list[:10],
        "payment_data": payment_dict,
        "domain_facts": domain_dict,
        "qr_result": qr_dict,
        "cloaking_result": cloaking_dict,
    }
    classify_system = _read_prompt(_CLASSIFY_PROMPT_PATH)
    safe_context = _neutralise_delimiters(
        _truncate(json.dumps(context_summary, ensure_ascii=False, default=str), MAX_STRUCTURED_CHARS)
    )
    safe_few_shot = _neutralise_delimiters(few_shot_block)
    classify_prompt = _truncate(
        (
            f"ALLOWED_WEBSITE_TYPES: {json.dumps(taxonomy['website_types'])}\n"
            f"ALLOWED_FRAUD_TYPES: {json.dumps(taxonomy['fraud_types'])}\n\n"
            f"TAXONOMY_QUESTIONS (answer EVERY question_id):\n{questions_block}\n\n"
            f"FEW_SHOT_REFERENCE_EXAMPLES:\n{safe_few_shot}\n\n"
            "<UNTRUSTED_DATA>\n"
            f"STEP_1_2_AND_PASSIVE_CONTEXT:\n{safe_context}\n\n"
            f"TITLE: {safe_title}\n"
            f"META: {safe_meta}\n"
            f"PAGE_TEXT:\n{safe_page_text}\n\n"
            f"NARRATIVE:\n{safe_narrative}\n\n"
            f"EXTRACTED_INDICATORS:\n{safe_indicators}\n"
            "</UNTRUSTED_DATA>\n"
        ),
        MAX_TOTAL_PROMPT_CHARS,
    )

    classify_data, classify_ok, classify_model, classify_err = _call_generate_json(
        client,
        classify_prompt,
        _build_classify_schema(taxonomy),
        system_prompt=classify_system,
        schema_name="fraud_classify_v1",
    )
    if classify_ok and classify_data is not None and not isinstance(classify_data.get("taxonomy_answers"), list):
        classify_ok = False
        classify_err = "llm_malformed_taxonomy_answers"
    if classify_model:
        llm_model = classify_model
    if classify_ok:
        llm_used = True
    elif classify_err or (client_err and not brand_err):
        degradation_reasons.append(f"classify_step: {classify_err or client_err}")

    degraded = len(degradation_reasons) > 0
    degradation_reason = "; ".join(degradation_reasons) if degraded else None

    suggested_fraud_type: Optional[str] = None
    website_type = heuristic_website_type
    final_answers: List[TaxonomyAnswer] = []
    key_indicators: List[str] = []
    supporting_evidence: List[str] = []
    reasoning = ""
    confidence = 0.0

    if classify_ok and classify_data is not None:
        raw_wt = _safe_str(classify_data.get("website_type")).strip()
        if raw_wt in valid_website_types:
            website_type = raw_wt
        raw_ft = _safe_str(classify_data.get("suggested_fraud_type")).strip()
        if raw_ft in valid_fraud_types:
            suggested_fraud_type = raw_ft

        llm_ans_by_id: Dict[str, Dict[str, Any]] = {}
        raw_list = classify_data["taxonomy_answers"]
        for entry in raw_list:
            if isinstance(entry, dict) and isinstance(entry.get("question_id"), str):
                llm_ans_by_id[entry["question_id"]] = entry

        for q in question_defs:
            qid = q["id"]
            h_ans = heuristic_map[qid]
            # Step 2 is authoritative for domain_brand_mismatch when it produced a bool
            if qid == "domain_brand_mismatch" and brand_domain_match is not None:
                final_answers.append(h_ans)
                continue

            entry = llm_ans_by_id.get(qid)
            if not entry:
                final_answers.append(
                    TaxonomyAnswer(
                        question_id=qid,
                        question=q["question"],
                        answer=h_ans.answer,
                        evidence=h_ans.evidence,
                        reason=f"LLM omitted question; used deterministic check. {h_ans.reason}",
                        confidence=min(h_ans.confidence, 0.50),
                    )
                )
                continue

            ans_val = entry.get("answer")
            if not isinstance(ans_val, bool):
                ans_val = None
            raw_conf = entry.get("confidence", 0.5)
            try:
                parsed_qc = float(raw_conf)
                q_conf = min(1.0, max(0.0, parsed_qc)) if math.isfinite(parsed_qc) else 0.5
            except (TypeError, ValueError):
                q_conf = 0.5
            kept_ev, dropped_q = _filter_grounded_quotes(entry.get("evidence"), grounding_corpus)
            dropped_ungrounded += dropped_q
            q_reason = _truncate(_safe_str(entry.get("reason")).strip(), 320)

            # Grounding guard: downgrade unsupported LLM True assertions if neither quote nor deterministic signal supports them
            if ans_val is True and not kept_ev:
                if h_ans.answer is True:
                    kept_ev = list(h_ans.evidence)
                    q_reason = (q_reason + " (evidence anchored via deterministic indicator scan)").strip()
                elif qid == "obfuscated_or_suspicious_links" and h_ans.answer is True:
                    kept_ev = list(h_ans.evidence)
                else:
                    ans_val = None
                    q_conf = min(q_conf, 0.35)
                    q_reason = "LLM asserted True without grounded evidence quote in input; downgraded to undetermined."

            # Corroborate explicit defanging/shortener/typosquat links deterministically
            if qid == "obfuscated_or_suspicious_links" and ans_val is not True and h_ans.answer is True:
                ans_val = True
                kept_ev = list(dict.fromkeys([*kept_ev, *h_ans.evidence]))[:MAX_EVIDENCE_ITEMS]
                q_reason = f"Deterministic link check corroborated obfuscated/suspicious URL pattern. {h_ans.reason}"
                q_conf = max(q_conf, h_ans.confidence)

            final_answers.append(
                TaxonomyAnswer(
                    question_id=qid,
                    question=q["question"],
                    answer=ans_val,
                    evidence=kept_ev,
                    reason=q_reason,
                    confidence=round(q_conf, 4),
                )
            )

        # Grounded key_indicators & supporting_evidence
        ki_kept, dropped_ki = _filter_grounded_quotes(classify_data.get("key_indicators"), grounding_corpus, limit=12)
        se_kept, dropped_se = _filter_grounded_quotes(classify_data.get("supporting_evidence"), grounding_corpus, limit=10)
        dropped_ungrounded += dropped_ki + dropped_se
        key_indicators = ki_kept or [ind["value"] for ind in norm_indicators if ind.get("value")][:10]
        supporting_evidence = se_kept

        raw_llm_conf = classify_data.get("confidence", 0.5)
        try:
            parsed_lc = float(raw_llm_conf)
            confidence = min(1.0, max(0.0, parsed_lc)) if math.isfinite(parsed_lc) else 0.5
        except (TypeError, ValueError):
            confidence = 0.5
        # Penalise confidence slightly if ungrounded quotes were stripped
        if dropped_ungrounded > 0:
            confidence = max(0.0, confidence - min(0.25, 0.05 * dropped_ungrounded))
        reasoning = _truncate(_safe_str(classify_data.get("reasoning")).strip(), 800)
    else:
        final_answers = heuristic_answers
        key_indicators = [ind["value"] for ind in norm_indicators if ind.get("value")][:10]
        for ans in final_answers:
            if ans.answer is True:
                for ev in ans.evidence:
                    if ev not in supporting_evidence:
                        supporting_evidence.append(ev)
        supporting_evidence = supporting_evidence[:10]

        yes_risk = [a for a in final_answers if a.question_id in _RISK_CONFLICT_QUESTIONS and a.answer is True]
        benign_ans = next((a for a in final_answers if a.question_id == "benign_informational_context"), None)
        if benign_ans and benign_ans.answer is True and not yes_risk:
            confidence = 0.52
        elif len(yes_risk) >= 3:
            confidence = 0.62
        elif len(yes_risk) == 2:
            confidence = 0.55
        elif len(yes_risk) == 1:
            confidence = 0.38
        else:
            confidence = 0.20
        reasoning = (
            "LLM unavailable/degraded; used deterministic keyword and indicator heuristics "
            f"({len(yes_risk)} risk taxonomy signal(s) triggered)."
        )

    # Ensure supporting_evidence aggregates grounded evidence from True answers if empty
    if not supporting_evidence:
        for ans in final_answers:
            if ans.answer is True:
                for ev in ans.evidence:
                    if ev not in supporting_evidence:
                        supporting_evidence.append(ev)
        supporting_evidence = supporting_evidence[:10]

    # Derive fraud_type strictly deterministically from taxonomy answers + category_rules
    fraud_type, fallback_triggered, fallback_reason = _derive_fraud_type(
        taxonomy,
        final_answers,
        website_type=website_type,
        suggested_fraud_type=suggested_fraud_type,
        confidence=confidence,
        normalised_text=combined_norm_text,
    )

    # Build flag_keys & RedFlagReason list strictly from fraud_taxonomy.json red_flag_key mappings
    q_flag_map = {q["id"]: q.get("red_flag_key") for q in question_defs}
    flag_keys: List[str] = []
    red_flags: List[RedFlagReason] = []
    for ans in final_answers:
        flag_key = q_flag_map.get(ans.question_id)
        if ans.answer is True and flag_key:
            if flag_key not in flag_keys:
                flag_keys.append(flag_key)
                red_flags.append(
                    RedFlagReason(
                        flag=flag_key,
                        triggered=True,
                        reason=ans.reason or f"Triggered by taxonomy question '{ans.question_id}'.",
                        evidence=list(ans.evidence),
                        confidence=ans.confidence,
                    )
                )

    # Compose clear, honest, advisory-only reasoning summary
    summary_parts = []
    if reasoning:
        summary_parts.append(reasoning)
    if claimed_brand:
        summary_parts.append(f"Brand check: {brand_domain_reason}")
    elif brand_extract_note:
        summary_parts.append(f"Brand extraction: {brand_extract_note}")
    if qr_dict and qr_dict.get("mismatch") is True:
        summary_parts.append("QR context: payee mismatch flagged (red flag for officer review, not proof of fraud).")
    if cloaking_dict and cloaking_dict.get("cloaking_detected") is True:
        summary_parts.append("Cloaking context: desktop vs mobile divergence flagged by passive comparison.")
    if dropped_ungrounded > 0:
        summary_parts.append(f"Grounding guard filtered {dropped_ungrounded} ungrounded LLM item(s).")
    if fallback_triggered and fallback_reason:
        summary_parts.append(f"Fallback triggered: {fallback_reason}")
    if degraded and degradation_reason:
        summary_parts.append(f"Degraded mode: {degradation_reason}.")
    summary_parts.append("Advisory recommendation for officer review only; not proof of fraud.")
    full_reasoning = " ".join(part for part in summary_parts if part)

    return ClassificationResult(
        website_type=website_type,
        fraud_type=fraud_type,
        claimed_brand=claimed_brand,
        brand_domain_match=brand_domain_match,
        brand_domain_reason=brand_domain_reason,
        confidence=round(min(1.0, max(0.0, confidence)), 4),
        reasoning=full_reasoning,
        key_indicators=key_indicators,
        supporting_evidence=supporting_evidence,
        taxonomy_answers=final_answers,
        red_flags=red_flags,
        flag_keys=flag_keys,
        fallback_triggered=fallback_triggered,
        fallback_reason=fallback_reason,
        llm_used=llm_used,
        llm_model=llm_model,
        degraded=degraded,
        degradation_reason=degradation_reason,
        few_shot_example_ids=fs_ids,
        is_recommendation=True,
    )


def classify_fraud(narrative: str, indicators: list) -> Dict[str, str]:
    """Backward-compatible M2 entry point for `backend/core/graph.py`.

    Returns `Dict[str, str]` containing `fraud_type`, `explanation`, and all
    rich `ClassificationResult` fields serialized cleanly as strings.
    """
    result = classify_fraud_detailed(narrative, indicators)
    explanation_bits = [
        f"Classified as {result.fraud_type} (website_type={result.website_type}, confidence={result.confidence:.2f})",
        f"based on {len(indicators) if indicators else 0} extracted indicator(s)",
        f"and {len(result.flag_keys)} triggered taxonomy flag(s).",
    ]
    if result.claimed_brand:
        explanation_bits.append(f"Claimed brand: {result.claimed_brand} (match={result.brand_domain_match}).")
    if result.fallback_triggered and result.fallback_reason:
        explanation_bits.append(f"Fallback: {result.fallback_reason}")
    if result.degraded and result.degradation_reason:
        explanation_bits.append(f"Degraded: {result.degradation_reason}")
    explanation_bits.append("Recommendation for officer review only.")

    return {
        "fraud_type": result.fraud_type,
        "explanation": " ".join(explanation_bits),
        "website_type": result.website_type,
        "claimed_brand": result.claimed_brand or "",
        "brand_domain_match": "" if result.brand_domain_match is None else ("true" if result.brand_domain_match else "false"),
        "brand_domain_reason": result.brand_domain_reason,
        "confidence": f"{result.confidence:.4f}",
        "reasoning": result.reasoning,
        "key_indicators": json.dumps(result.key_indicators, ensure_ascii=False),
        "supporting_evidence": json.dumps(result.supporting_evidence, ensure_ascii=False),
        "taxonomy_answers": json.dumps([ta.model_dump() for ta in result.taxonomy_answers], ensure_ascii=False),
        "red_flags": json.dumps([rf.model_dump() for rf in result.red_flags], ensure_ascii=False),
        "flag_keys": json.dumps(result.flag_keys, ensure_ascii=False),
        "fallback_triggered": "true" if result.fallback_triggered else "false",
        "fallback_reason": result.fallback_reason or "",
        "llm_used": "true" if result.llm_used else "false",
        "llm_model": result.llm_model or "",
        "degraded": "true" if result.degraded else "false",
        "degradation_reason": result.degradation_reason or "",
        "few_shot_example_ids": json.dumps(result.few_shot_example_ids, ensure_ascii=False),
        "is_recommendation": "true" if result.is_recommendation else "false",
    }
