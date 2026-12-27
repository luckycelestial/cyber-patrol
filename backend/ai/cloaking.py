"""Passive Desktop vs. Mobile cloaking similarity analysis (M4).

Implements deterministic, rule-based mobile-cloaking feature extraction inspired
by the *Cloak of Visibility* (IEEE S&P 2016, DOI: 10.1109/SP.2016.50) and mobile-cloaking feature sets
without any trained classifier, headless browsing, or outbound network calls.

Adapter note for ``backend/core/cloaking.py`` (left untouched by Member 1):
    Member 2/4 can replace the body of ``backend/core/cloaking.py`` with a thin
    delegation wrapper so existing callers continue to work unchanged::

        from typing import Any, Dict
        from backend.ai.cloaking import (
            compare_captures,
            diff_user_agents as _ai_diff_user_agents,
        )

        def diff_user_agents(desktop_html: str, mobile_html: str, **kwargs: Any) -> Dict[str, Any]:
            return _ai_diff_user_agents(desktop_html, mobile_html, **kwargs)

All outputs carry ``is_recommendation=True`` and plain-English ``reasons``; a
positive flag is a lead for officer review, never standalone proof of fraud.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple, Union
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import cv2
import numpy as np
from bs4 import BeautifulSoup, Comment, NavigableString, Tag
from rapidfuzz import fuzz

from contracts.schemas import CaptureSnapshot, CloakingFeatures, CloakingResult

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_CONFIG_PATH = _REPO_ROOT / "contracts" / "cloaking_config.json"

MAX_HTML_CHARS = 2_000_000
MAX_TEXT_FOR_FUZZ = 200_000

_DEFAULT_CONFIG: Dict[str, Any] = {
    "version": "1.0",
    "thresholds": {
        "form_diff_flag": 0.4,
        "payment_diff_flag": 0.4,
        "redirect_chain_diff_flag": 0.5,
        "text_diff_alert": 0.55,
        "phash_distance_flag": 18.0,
        "combined_score_flag": 0.55,
    },
    "weights": {
        "final_domain_differs": 0.35,
        "form_diff_score": 0.25,
        "payment_diff_score": 0.25,
        "redirect_chain_diff_score": 0.10,
        "text_diff": 0.03,
        "screenshot_phash": 0.02,
    },
    "rules": {
        "require_substantive_signal": True,
        "substantive_signals": [
            "final_domain_differs",
            "form_diff_score",
            "payment_diff_score",
            "redirect_chain_diff_score",
        ],
    },
}

_SENSITIVE_EXACT_TOKENS: Set[str] = {
    "password",
    "passwd",
    "pwd",
    "passcode",
    "otp",
    "pin",
    "mpin",
    "tpin",
    "cvv",
    "cvc",
    "csc",
    "card",
    "cardno",
    "ccnum",
    "aadhaar",
    "aadhar",
    "uidai",
    "pan",
    "panno",
    "custid",
    "userid",
    "acct",
    "ifsc",
    "iban",
    "netbanking",
    "debit",
    "credit",
    "ssn",
    "kyc",
    "expiry",
    "routing",
}

_SENSITIVE_SUBSTRINGS: Tuple[str, ...] = (
    "password",
    "passwd",
    "passcode",
    "one_time_pass",
    "onetimepass",
    "mpin",
    "tpin",
    "card_number",
    "cardnumber",
    "card_no",
    "cardno",
    "ccnum",
    "aadhaar",
    "aadhar",
    "customer_id",
    "customerid",
    "cust_id",
    "custid",
    "account_no",
    "account_number",
    "acct_no",
    "pan_card",
    "pancard",
    "pan_no",
    "netbanking",
    "exp_date",
    "debit_card",
    "credit_card",
)

_IGNORED_INPUT_TYPES: Set[str] = {"submit", "button", "reset", "image"}

_UPI_URI_RE = re.compile(r"upi://pay(?:\?[^\s\"'<>)]*)?", re.IGNORECASE)
_EMAIL_RE = re.compile(r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b")
_UPI_ID_RE = re.compile(
    r"(?<![a-zA-Z0-9._%+-])([a-zA-Z0-9._-]{2,64}@[a-zA-Z][a-zA-Z0-9]{1,31})(?!\.[a-zA-Z])",
    re.IGNORECASE,
)

_KNOWN_UPI_HANDLES: Set[str] = {
    "abfspay",
    "airtel",
    "apl",
    "axl",
    "barodampay",
    "fbl",
    "freecharge",
    "hdfcbank",
    "ibl",
    "icici",
    "indus",
    "jupiteraxis",
    "kotak",
    "mbk",
    "okaxis",
    "okbizaxis",
    "okdemo",
    "okexample",
    "okhdfcbank",
    "okicici",
    "oksbi",
    "paytm",
    "pingpay",
    "pnb",
    "postbank",
    "sbi",
    "slice",
    "unionbank",
    "upi",
    "waaxis",
    "wahdfcbank",
    "waicici",
    "wasbi",
    "ybl",
}

_PAYMENT_GATEWAYS: Tuple[str, ...] = (
    "razorpay",
    "paytm",
    "phonepe",
    "gpay",
    "googlepay",
    "bharatpe",
    "bhim",
    "cashfree",
    "payu",
    "ccavenue",
    "instamojo",
    "billdesk",
    "mobikwik",
    "amazonpay",
    "stripe",
    "paypal",
)

_QR_CUE_RE = re.compile(
    r"(?:^|[^a-z0-9])(qr|qrcode|qr[-_\s]?code|scan\s*(?:to|&|and)\s*pay|upi\s*qr|bhim\s*qr|payment\s*qr)(?:[^a-z0-9]|$)",
    re.IGNORECASE,
)

_SOFT_PAYMENT_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("pay_now", re.compile(r"\b(?:pay\s+now|pay\s+via\s+upi|proceed\s+to\s+pay|make\s+payment|complete\s+payment)\b", re.IGNORECASE)),
    ("fee_demand", re.compile(r"\b(?:verification|processing|registration|token|unlock|customs)\s+fee\b", re.IGNORECASE)),
    ("card_details", re.compile(r"\b(?:credit\s+card|debit\s+card|card\s+number|cvv|cvc)\b", re.IGNORECASE)),
    ("netbanking", re.compile(r"\bnet\s*-?\s*banking\b", re.IGNORECASE)),
    ("checkout", re.compile(r"\bcheckout\b", re.IGNORECASE)),
)

_NEGATED_PAYMENT_RE = re.compile(
    r"\bno\s+(?:[a-z-]+\s+){0,4}(?:payments?|fees?|card|upi|checkout|pay)\b",
    re.IGNORECASE,
)


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _jaccard(a: Set[Any], b: Set[Any]) -> float:
    if not a and not b:
        return 1.0
    union = a | b
    if not union:
        return 1.0
    return len(a & b) / len(union)


def _safe_float(value: Any, default: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if num != num:  # NaN
        return default
    return num


def load_cloaking_config(config_path: Optional[str] = None) -> Tuple[Dict[str, Any], List[str], bool]:
    """Load tunable cloaking thresholds, weights, and rules from JSON config."""
    warnings: List[str] = []
    degraded = False
    path = Path(config_path) if config_path else _DEFAULT_CONFIG_PATH

    config: Dict[str, Any] = {
        "version": _DEFAULT_CONFIG["version"],
        "thresholds": dict(_DEFAULT_CONFIG["thresholds"]),
        "weights": dict(_DEFAULT_CONFIG["weights"]),
        "rules": {
            "require_substantive_signal": _DEFAULT_CONFIG["rules"]["require_substantive_signal"],
            "substantive_signals": list(_DEFAULT_CONFIG["rules"]["substantive_signals"]),
        },
    }

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("Cloaking config root must be a JSON object.")
    except Exception as exc:
        msg = f"Failed to load cloaking config '{path}': {exc}; using built-in defaults."
        logger.warning(msg)
        warnings.append(msg)
        return config, warnings, True

    if "version" in raw:
        config["version"] = str(raw["version"])

    raw_thresholds = raw.get("thresholds")
    if isinstance(raw_thresholds, dict):
        for key, default_val in _DEFAULT_CONFIG["thresholds"].items():
            if key in raw_thresholds:
                config["thresholds"][key] = _safe_float(raw_thresholds[key], default_val)
    elif raw_thresholds is not None:
        warnings.append("Config 'thresholds' is not an object; using defaults.")
        degraded = True

    raw_weights = raw.get("weights")
    if isinstance(raw_weights, dict):
        for key, default_val in _DEFAULT_CONFIG["weights"].items():
            if key in raw_weights:
                config["weights"][key] = max(0.0, _safe_float(raw_weights[key], default_val))
    elif raw_weights is not None:
        warnings.append("Config 'weights' is not an object; using defaults.")
        degraded = True

    raw_rules = raw.get("rules")
    if isinstance(raw_rules, dict):
        if "require_substantive_signal" in raw_rules:
            config["rules"]["require_substantive_signal"] = bool(raw_rules["require_substantive_signal"])
        subs = raw_rules.get("substantive_signals")
        if isinstance(subs, list):
            valid = {
                "final_domain_differs",
                "form_diff_score",
                "payment_diff_score",
                "redirect_chain_diff_score",
            }
            filtered = [str(s) for s in subs if str(s) in valid]
            config["rules"]["substantive_signals"] = filtered
    elif raw_rules is not None:
        warnings.append("Config 'rules' is not an object; using defaults.")
        degraded = True

    return config, warnings, degraded


def _coerce_snapshot(snapshot: Union[CaptureSnapshot, Dict[str, Any]], default_ua: str) -> CaptureSnapshot:
    if isinstance(snapshot, CaptureSnapshot):
        return snapshot
    if isinstance(snapshot, dict):
        data = dict(snapshot)
        data.setdefault("user_agent", default_ua)
        data.setdefault("url", "")
        return CaptureSnapshot.model_validate(data)
    raise TypeError(f"Expected CaptureSnapshot or dict, got {type(snapshot).__name__}")


def _truncate_html(html: Any, label: str, warnings: List[str]) -> Tuple[str, bool, int]:
    if html is None:
        return "", False, 0
    text = html if isinstance(html, str) else str(html)
    orig_len = len(text)
    if orig_len > MAX_HTML_CHARS:
        warnings.append(
            f"{label} HTML truncated from {orig_len} to {MAX_HTML_CHARS} chars for safe passive parsing."
        )
        return text[:MAX_HTML_CHARS], True, orig_len
    return text, False, orig_len


def _parse_html(html: str, label: str, warnings: List[str]) -> Tuple[Optional[BeautifulSoup], bool]:
    if not html or not html.strip():
        return None, False
    try:
        soup = BeautifulSoup(html, "html.parser")
        return soup, False
    except Exception as exc:
        msg = f"Failed to parse {label} HTML safely: {exc}."
        logger.warning(msg)
        warnings.append(msg)
        return None, True


def normalize_url(url: Optional[str]) -> str:
    """Normalize URL by ignoring scheme, www., default ports, trailing slashes, and fragment."""
    if not url:
        return ""
    raw = str(url).strip()
    if not raw:
        return ""

    candidate = raw if "://" in raw else f"https://{raw}"
    try:
        parts = urlsplit(candidate)
    except ValueError:
        return raw.lower().rstrip("/")

    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]

    port: Optional[int] = None
    try:
        port = parts.port
    except ValueError:
        port = None

    netloc = host
    if port is not None and port not in (80, 443):
        netloc = f"{host}:{port}"

    path = re.sub(r"/{2,}", "/", parts.path or "")
    path = path.rstrip("/")
    query_pairs = sorted(parse_qsl(parts.query, keep_blank_values=True))
    query = urlencode(query_pairs)

    return urlunsplit(("", netloc, path, query, "")).lstrip("/") if not netloc else f"{netloc}{path}" + (f"?{query}" if query else "")


def extract_domain(url: Optional[str]) -> str:
    """Extract lowercase hostname without leading 'www.' or default port."""
    if not url:
        return ""
    raw = str(url).strip()
    if not raw:
        return ""
    candidate = raw if "://" in raw else f"https://{raw}"
    try:
        parts = urlsplit(candidate)
        host = (parts.hostname or "").lower()
    except ValueError:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def _normalize_text_for_comparison(text: str) -> str:
    if not text:
        return ""
    # Preserve ASCII alphanumerics, Unicode word chars, and Tamil combining marks.
    cleaned = re.sub(r"[^\w\s\u0b80-\u0bff]", " ", text.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


_NON_VISIBLE_TAGS: Set[str] = {"script", "style", "noscript", "svg", "template", "head"}


def extract_visible_text(soup: Optional[BeautifulSoup]) -> str:
    """Extract visible text from parsed HTML without mutating or re-parsing the DOM."""
    if soup is None:
        return ""
    parts: List[str] = []
    stack: List[Any] = [soup]
    while stack:
        node = stack.pop()
        if isinstance(node, Comment):
            continue
        if isinstance(node, NavigableString):
            text = str(node).strip()
            if text:
                parts.append(text)
            continue
        if isinstance(node, Tag) and (node.name or "").lower() in _NON_VISIBLE_TAGS:
            continue
        children = getattr(node, "contents", None)
        if children:
            stack.extend(reversed(children))
    return re.sub(r"\s+", " ", " ".join(parts)).strip()


def _compute_text_similarity(desktop_text: str, mobile_text: str) -> Tuple[float, Dict[str, Any]]:
    norm_d = _normalize_text_for_comparison(desktop_text)
    norm_m = _normalize_text_for_comparison(mobile_text)

    if not norm_d and not norm_m:
        return 1.0, {"token_jaccard": 1.0, "token_set_ratio": 1.0, "desktop_tokens": 0, "mobile_tokens": 0}
    if not norm_d or not norm_m:
        return 0.0, {
            "token_jaccard": 0.0,
            "token_set_ratio": 0.0,
            "desktop_tokens": len(norm_d.split()),
            "mobile_tokens": len(norm_m.split()),
        }

    tokens_d = set(norm_d.split())
    tokens_m = set(norm_m.split())
    jaccard = _jaccard(tokens_d, tokens_m)
    fuzz_score = fuzz.token_set_ratio(norm_d[:MAX_TEXT_FOR_FUZZ], norm_m[:MAX_TEXT_FOR_FUZZ]) / 100.0
    similarity = _clamp01(0.5 * jaccard + 0.5 * fuzz_score)
    return round(similarity, 4), {
        "token_jaccard": round(jaccard, 4),
        "token_set_ratio": round(fuzz_score, 4),
        "desktop_tokens": len(tokens_d),
        "mobile_tokens": len(tokens_m),
    }


def _is_sensitive_field(field: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
    ftype = str(field.get("type") or "").strip().lower()
    if ftype == "password":
        return True, "password"

    combined = " ".join(
        str(field.get(k) or "") for k in ("name", "id", "placeholder", "autocomplete", "label")
    ).lower()
    if not combined.strip():
        return False, None

    for sub in _SENSITIVE_SUBSTRINGS:
        if sub in combined:
            return True, sub

    tokens = [t for t in re.split(r"[^a-z0-9]+", combined) if t]
    for tok in tokens:
        if tok in _SENSITIVE_EXACT_TOKENS:
            return True, tok

    return False, None


def _normalize_form_entry(form: Dict[str, Any], base_url: str) -> Dict[str, Any]:
    raw_action = str(form.get("action") or "").strip()
    if raw_action and base_url and "://" not in raw_action and not raw_action.startswith("mailto:"):
        resolved_action = urljoin(base_url, raw_action)
    else:
        resolved_action = raw_action or base_url

    action_domain = extract_domain(resolved_action)
    base_domain = extract_domain(base_url)
    action_path = ""
    if resolved_action:
        try:
            parts = urlsplit(resolved_action if "://" in resolved_action else f"https://{resolved_action}")
            action_path = re.sub(r"/{2,}", "/", parts.path or "").rstrip("/").lower()
        except ValueError:
            action_path = raw_action.lower()

    raw_inputs = form.get("inputs")
    if raw_inputs is None:
        raw_inputs = form.get("fields") or []

    inputs: List[Dict[str, str]] = []
    sensitive_hits: Set[str] = set()
    for item in raw_inputs:
        if isinstance(item, str):
            norm_item = {"name": item.strip().lower(), "type": "text"}
        elif isinstance(item, dict):
            ftype = str(item.get("type") or "text").strip().lower()
            if ftype in _IGNORED_INPUT_TYPES:
                continue
            norm_item = {
                "name": str(item.get("name") or item.get("id") or "").strip().lower(),
                "type": ftype,
                "id": str(item.get("id") or "").strip().lower(),
                "placeholder": str(item.get("placeholder") or "").strip().lower(),
                "autocomplete": str(item.get("autocomplete") or "").strip().lower(),
            }
        else:
            continue

        inputs.append(norm_item)
        is_sens, label = _is_sensitive_field(norm_item)
        if is_sens and label:
            sensitive_hits.add(label)

    method = str(form.get("method") or "get").strip().lower()
    is_external = bool(action_domain and base_domain and action_domain != base_domain)

    return {
        "action": normalize_url(resolved_action) if resolved_action else "",
        "action_domain": action_domain,
        "action_path": action_path,
        "is_external_action": is_external,
        "method": method,
        "inputs": inputs,
        "sensitive_fields": sorted(sensitive_hits),
    }


def extract_forms(soup: Optional[BeautifulSoup], base_url: str = "") -> List[Dict[str, Any]]:
    """Extract normalized form metadata passively from HTML."""
    if soup is None:
        return []
    forms: List[Dict[str, Any]] = []
    for form_tag in soup.find_all("form"):
        inputs: List[Dict[str, Any]] = []
        for field in form_tag.find_all(["input", "select", "textarea"]):
            tag_name = field.name.lower()
            default_type = tag_name if tag_name in ("select", "textarea") else "text"
            inputs.append(
                {
                    "name": field.get("name") or "",
                    "id": field.get("id") or "",
                    "type": field.get("type") or default_type,
                    "placeholder": field.get("placeholder") or "",
                    "autocomplete": field.get("autocomplete") or "",
                }
            )
        forms.append(
            _normalize_form_entry(
                {
                    "action": form_tag.get("action") or "",
                    "method": form_tag.get("method") or "get",
                    "inputs": inputs,
                },
                base_url,
            )
        )
    return forms


def _compute_form_diff(
    desktop_forms: List[Dict[str, Any]],
    mobile_forms: List[Dict[str, Any]],
) -> Tuple[float, Dict[str, Any]]:
    d_count = len(desktop_forms)
    m_count = len(mobile_forms)

    d_sens: Set[str] = set()
    m_sens: Set[str] = set()
    d_domains: Set[str] = set()
    m_domains: Set[str] = set()
    d_ext_domains: Set[str] = set()
    m_ext_domains: Set[str] = set()
    d_paths: Set[str] = set()
    m_paths: Set[str] = set()
    d_fields: Set[Tuple[str, str]] = set()
    m_fields: Set[Tuple[str, str]] = set()
    d_post = 0
    m_post = 0

    for form in desktop_forms:
        d_sens.update(form["sensitive_fields"])
        if form["action_domain"]:
            d_domains.add(form["action_domain"])
        if form["is_external_action"] and form["action_domain"]:
            d_ext_domains.add(form["action_domain"])
        d_paths.add(form["action_path"])
        if form["method"] == "post":
            d_post += 1
        for inp in form["inputs"]:
            d_fields.add((inp.get("type", "text"), inp.get("name", "")))

    for form in mobile_forms:
        m_sens.update(form["sensitive_fields"])
        if form["action_domain"]:
            m_domains.add(form["action_domain"])
        if form["is_external_action"] and form["action_domain"]:
            m_ext_domains.add(form["action_domain"])
        m_paths.add(form["action_path"])
        if form["method"] == "post":
            m_post += 1
        for inp in form["inputs"]:
            m_fields.add((inp.get("type", "text"), inp.get("name", "")))

    sens_sym = sorted(d_sens ^ m_sens)
    ext_mismatch = d_ext_domains != m_ext_domains
    domain_diff = 1.0 - _jaccard(d_domains, m_domains)
    path_diff = 1.0 - _jaccard(d_paths, m_paths)
    field_diff = 1.0 - _jaccard(d_fields, m_fields)

    if d_count == 0 and m_count == 0:
        score = 0.0
        count_diff = 0.0
    elif d_count == 0 or m_count == 0:
        count_diff = 1.0
        if sens_sym:
            score = min(1.0, 0.85 + 0.05 * len(sens_sym))
        elif ext_mismatch:
            score = 0.65
        elif d_post > 0 or m_post > 0:
            score = 0.50
        else:
            # Simple non-sensitive GET/search form on only one viewport.
            score = 0.25
    else:
        count_diff = abs(d_count - m_count) / max(d_count, m_count)
        score = 0.50 * domain_diff + 0.15 * count_diff + 0.15 * path_diff + 0.20 * field_diff
        if sens_sym:
            score = max(score, min(1.0, 0.70 + 0.10 * len(sens_sym)))
        if ext_mismatch:
            score = max(score, 0.60)

    score = round(_clamp01(score), 4)
    details = {
        "desktop_form_count": d_count,
        "mobile_form_count": m_count,
        "desktop_action_domains": sorted(d_domains),
        "mobile_action_domains": sorted(m_domains),
        "desktop_external_action_domains": sorted(d_ext_domains),
        "mobile_external_action_domains": sorted(m_ext_domains),
        "desktop_sensitive_fields": sorted(d_sens),
        "mobile_sensitive_fields": sorted(m_sens),
        "sensitive_field_asymmetry": sens_sym,
        "action_domain_mismatch": bool(d_domains != m_domains),
        "external_action_mismatch": ext_mismatch,
        "count_diff": round(count_diff, 4),
        "action_domain_diff": round(domain_diff, 4),
        "action_path_diff": round(path_diff, 4),
        "field_diff": round(field_diff, 4),
    }
    return score, details


def _parse_upi_uri(uri: str) -> Tuple[str, Optional[str], Optional[str]]:
    raw = uri.strip()
    try:
        parts = urlsplit(raw)
        params = dict((k.lower(), v.strip()) for k, v in parse_qsl(parts.query, keep_blank_values=False))
    except ValueError:
        return raw.lower(), None, None

    pa = params.get("pa", "").lower() or None
    am = params.get("am", "").strip() or None
    sorted_q = urlencode(sorted(params.items()))
    canonical = f"upi://pay?{sorted_q}" if sorted_q else "upi://pay"
    return canonical, pa, am


def _extract_upi_ids_from_text(text: str) -> Set[str]:
    if not text:
        return set()
    email_spans = [m.span() for m in _EMAIL_RE.finditer(text)]
    ids: Set[str] = set()
    for match in _UPI_ID_RE.finditer(text):
        start, end = match.span(1)
        if any(es <= start and end <= ee for es, ee in email_spans):
            continue
        candidate = match.group(1).lower()
        handle = candidate.split("@", 1)[1]
        if handle in _KNOWN_UPI_HANDLES:
            ids.add(candidate)
    return ids


def extract_payment_elements(soup: Optional[BeautifulSoup], visible_text: str = "") -> List[str]:
    """Extract passive payment cues (UPI URIs, UPI IDs, gateways, QR cues, payment keywords)."""
    elements: Set[str] = set()
    text_chunks: List[str] = []
    if visible_text:
        text_chunks.append(visible_text)

    if soup is not None:
        # Scan parsed tag attributes (already HTML-unescaped by BeautifulSoup)
        # rather than raw str(soup) so '&amp;' in query strings is decoded properly.
        for tag in soup.find_all(["a", "script", "iframe", "form", "link", "input", "img", "canvas", "svg", "button", "object", "div", "span"]):
            attr_values: List[str] = []
            for attr_name, val in tag.attrs.items():
                attr_low = str(attr_name).lower()
                if attr_low in (
                    "href", "src", "action", "data", "value", "alt", "id",
                    "class", "title", "aria-label", "name", "onclick",
                ) or attr_low.startswith("data-"):
                    if isinstance(val, list):
                        attr_values.extend(str(v) for v in val)
                    elif val is not None:
                        attr_values.append(str(val))
            if not attr_values:
                continue
            joined = " ".join(attr_values)
            joined_lower = joined.lower()

            for match in _UPI_URI_RE.finditer(joined):
                elements.add(match.group(0).strip())

            if tag.name in ("a", "script", "iframe", "form", "link", "input", "img", "canvas", "svg", "button", "object"):
                for gw in _PAYMENT_GATEWAYS:
                    if re.search(rf"(?:^|[^a-z0-9]){re.escape(gw)}(?:[^a-z0-9]|$)", joined_lower):
                        elements.add(f"gateway:{gw}")

            if tag.name in ("img", "canvas", "svg", "a"):
                if _QR_CUE_RE.search(joined):
                    elements.add("qr_cue:image")

            if tag.name in ("button", "a", "form"):
                tag_text = tag.get_text(" ", strip=True)
                if tag_text:
                    text_chunks.append(tag_text)

        if not visible_text:
            text_chunks.append(extract_visible_text(soup))

    combined_text = " ".join(text_chunks)
    for match in _UPI_URI_RE.finditer(combined_text):
        elements.add(match.group(0).strip())

    for upi_id in _extract_upi_ids_from_text(combined_text):
        elements.add(upi_id)

    scrubbed_text = _NEGATED_PAYMENT_RE.sub(" ", combined_text.lower())
    for gw in _PAYMENT_GATEWAYS:
        if re.search(rf"(?:^|[^a-z0-9]){re.escape(gw)}(?:[^a-z0-9]|$)", scrubbed_text):
            elements.add(f"gateway:{gw}")

    if _QR_CUE_RE.search(scrubbed_text):
        elements.add("qr_cue:text")

    for label, pattern in _SOFT_PAYMENT_PATTERNS:
        if pattern.search(scrubbed_text):
            elements.add(f"kw:{label}")

    return sorted(elements)


def _categorize_payment_elements(raw_elements: Sequence[str]) -> Dict[str, Set[str]]:
    upi_uris: Set[str] = set()
    upi_ids: Set[str] = set()
    upi_amounts: Set[str] = set()
    gateways: Set[str] = set()
    qr_cues: Set[str] = set()
    soft_keywords: Set[str] = set()

    for raw in raw_elements:
        item = str(raw or "").strip()
        if not item:
            continue
        low = item.lower()

        if low.startswith("upi://pay"):
            canonical, pa, am = _parse_upi_uri(item)
            upi_uris.add(canonical)
            if pa:
                upi_ids.add(pa)
            if am:
                upi_amounts.add(f"{pa or ''}:{am}")
            continue

        if low.startswith("gateway:"):
            gateways.add(low.split(":", 1)[1].strip())
            continue

        if low.startswith("qr_cue:"):
            qr_cues.add("qr")
            continue

        if low.startswith("kw:"):
            soft_keywords.add(low.split(":", 1)[1].strip())
            continue

        # Classify free-form pre-populated strings from CaptureSnapshot.payment_elements.
        extracted_ids = _extract_upi_ids_from_text(item)
        if extracted_ids:
            upi_ids.update(extracted_ids)
        matched_strong = False
        for gw in _PAYMENT_GATEWAYS:
            if re.search(rf"(?:^|[^a-z0-9]){re.escape(gw)}(?:[^a-z0-9]|$)", low):
                gateways.add(gw)
                matched_strong = True
        if _QR_CUE_RE.search(low):
            qr_cues.add("qr")
            matched_strong = True
        if not matched_strong and not extracted_ids:
            scrubbed = _NEGATED_PAYMENT_RE.sub(" ", low)
            matched_soft = False
            for label, pattern in _SOFT_PAYMENT_PATTERNS:
                if pattern.search(scrubbed):
                    soft_keywords.add(label)
                    matched_soft = True
            if not matched_soft and scrubbed.strip():
                soft_keywords.add(re.sub(r"\s+", "_", scrubbed.strip()[:60]))

    return {
        "upi_uris": upi_uris,
        "upi_ids": upi_ids,
        "upi_amounts": upi_amounts,
        "gateways": gateways,
        "qr_cues": qr_cues,
        "soft_keywords": soft_keywords,
    }


def _compute_payment_diff(
    desktop_elements: Sequence[str],
    mobile_elements: Sequence[str],
) -> Tuple[float, Dict[str, Any]]:
    d = _categorize_payment_elements(desktop_elements)
    m = _categorize_payment_elements(mobile_elements)

    d_strong: Set[str] = (
        {f"upi_uri:{u}" for u in d["upi_uris"]}
        | {f"upi_id:{i}" for i in d["upi_ids"]}
        | {f"gateway:{g}" for g in d["gateways"]}
        | {f"qr:{q}" for q in d["qr_cues"]}
    )
    m_strong: Set[str] = (
        {f"upi_uri:{u}" for u in m["upi_uris"]}
        | {f"upi_id:{i}" for i in m["upi_ids"]}
        | {f"gateway:{g}" for g in m["gateways"]}
        | {f"qr:{q}" for q in m["qr_cues"]}
    )

    d_all = d_strong | {f"kw:{k}" for k in d["soft_keywords"]}
    m_all = m_strong | {f"kw:{k}" for k in m["soft_keywords"]}

    strong_diff = 1.0 - _jaccard(d_strong, m_strong)
    kw_sym = d["soft_keywords"] ^ m["soft_keywords"]
    upi_id_mismatch = bool(d["upi_ids"] != m["upi_ids"])
    upi_amount_mismatch = bool(d["upi_amounts"] != m["upi_amounts"] and d["upi_ids"] == m["upi_ids"] and d["upi_ids"])

    if not d_all and not m_all:
        score = 0.0
    elif bool(d_strong) != bool(m_strong):
        # Payment mechanism (UPI / QR / gateway) appears on only one user agent.
        strong_count = len(d_strong ^ m_strong)
        score = min(1.0, 0.85 + 0.05 * min(strong_count, 3))
    elif d_strong or m_strong:
        score = strong_diff
        if upi_id_mismatch:
            score = max(score, 0.85)
        elif upi_amount_mismatch:
            score = max(score, 0.70)
        elif kw_sym:
            score = max(score, min(0.55, 0.25 + 0.10 * len(kw_sym)))
    else:
        # Soft payment keywords only.
        if len(kw_sym) == 0:
            score = 0.0
        elif len(kw_sym) == 1:
            score = 0.25
        else:
            score = min(0.65, 0.25 + 0.15 * len(kw_sym))

    score = round(_clamp01(score), 4)
    details = {
        "desktop_payment_count": len(d_all),
        "mobile_payment_count": len(m_all),
        "desktop_upi_ids": sorted(d["upi_ids"]),
        "mobile_upi_ids": sorted(m["upi_ids"]),
        "desktop_gateways": sorted(d["gateways"]),
        "mobile_gateways": sorted(m["gateways"]),
        "desktop_qr_cues": sorted(d["qr_cues"]),
        "mobile_qr_cues": sorted(m["qr_cues"]),
        "desktop_keywords": sorted(d["soft_keywords"]),
        "mobile_keywords": sorted(m["soft_keywords"]),
        "upi_id_mismatch": upi_id_mismatch,
        "upi_amount_mismatch": upi_amount_mismatch,
        "strong_diff": round(strong_diff, 4),
    }
    return score, details


def _canonicalize_redirect_chain(snapshot: CaptureSnapshot) -> List[str]:
    raw_chain: List[str] = []
    if snapshot.redirect_chain:
        raw_chain = [str(u).strip() for u in snapshot.redirect_chain if str(u).strip()]
    else:
        if snapshot.url and snapshot.url.strip():
            raw_chain.append(snapshot.url.strip())
        if snapshot.final_url and snapshot.final_url.strip():
            raw_chain.append(snapshot.final_url.strip())

    deduped: List[str] = []
    last_norm: Optional[str] = None
    for entry in raw_chain:
        norm = normalize_url(entry)
        if not norm:
            continue
        if norm != last_norm:
            deduped.append(norm)
            last_norm = norm
    return deduped


def _compute_redirect_chain_diff(
    desktop: CaptureSnapshot,
    mobile: CaptureSnapshot,
) -> Tuple[float, Dict[str, Any]]:
    d_chain = _canonicalize_redirect_chain(desktop)
    m_chain = _canonicalize_redirect_chain(mobile)

    d_domains_list = [extract_domain(u) for u in d_chain if extract_domain(u)]
    m_domains_list = [extract_domain(u) for u in m_chain if extract_domain(u)]
    d_domains = set(d_domains_list)
    m_domains = set(m_domains_list)

    d_inter = set(d_domains_list[1:-1]) if len(d_domains_list) > 2 else set()
    m_inter = set(m_domains_list[1:-1]) if len(m_domains_list) > 2 else set()

    if not d_chain and not m_chain:
        return 0.0, {
            "desktop_hop_count": 0,
            "mobile_hop_count": 0,
            "desktop_domains": [],
            "mobile_domains": [],
            "desktop_intermediate_domains": [],
            "mobile_intermediate_domains": [],
            "hop_count_diff": 0.0,
            "domain_set_diff": 0.0,
            "intermediate_diff": 0.0,
            "final_hop_diff": 0.0,
        }

    if d_chain == m_chain:
        score = 0.0
        hop_count_diff = 0.0
        domain_set_diff = 0.0
        inter_diff = 0.0
        final_hop_diff = 0.0
    else:
        hop_count_diff = abs(len(d_chain) - len(m_chain)) / max(len(d_chain), len(m_chain), 1)
        domain_set_diff = 1.0 - _jaccard(d_domains, m_domains)
        inter_diff = 0.0 if d_inter == m_inter else 1.0 - _jaccard(d_inter, m_inter)
        d_last = d_domains_list[-1] if d_domains_list else ""
        m_last = m_domains_list[-1] if m_domains_list else ""
        final_hop_diff = 1.0 if d_last != m_last else 0.0
        score = 0.30 * hop_count_diff + 0.40 * domain_set_diff + 0.15 * inter_diff + 0.15 * final_hop_diff

    score = round(_clamp01(score), 4)
    return score, {
        "desktop_hop_count": len(d_chain),
        "mobile_hop_count": len(m_chain),
        "desktop_domains": sorted(d_domains),
        "mobile_domains": sorted(m_domains),
        "desktop_intermediate_domains": sorted(d_inter),
        "mobile_intermediate_domains": sorted(m_inter),
        "extra_mobile_domains": sorted(m_domains - d_domains),
        "extra_desktop_domains": sorted(d_domains - m_domains),
        "hop_count_diff": round(hop_count_diff, 4),
        "domain_set_diff": round(domain_set_diff, 4),
        "intermediate_diff": round(inter_diff, 4),
        "final_hop_diff": round(final_hop_diff, 4),
    }


def _resolve_local_screenshot_path(path_str: str) -> Optional[Path]:
    candidate = Path(path_str)
    if candidate.is_file():
        return candidate
    if not candidate.is_absolute():
        repo_relative = _REPO_ROOT / candidate
        if repo_relative.is_file():
            return repo_relative
    return None


def compute_phash(image_path: str) -> Tuple[Optional[np.ndarray], str]:
    """Compute a 64-bit perceptual hash using OpenCV DCT and NumPy only.

    Algorithm: grayscale -> resize 32x32 -> ``cv2.dct`` -> top-left 8x8 block ->
    compare coefficients to the median of the 63 AC terms (excluding DC [0, 0]).
    Returns ``(hash_bits, status)`` where ``status`` is ``"ok"``,
    ``"missing_file"``, or ``"unreadable"``.
    """
    resolved = _resolve_local_screenshot_path(image_path)
    if resolved is None:
        return None, "missing_file"

    img: Optional[np.ndarray] = None
    try:
        img = cv2.imread(str(resolved), cv2.IMREAD_GRAYSCALE)
        if img is None:
            # Handle Windows non-ASCII paths cleanly.
            buf = np.fromfile(str(resolved), dtype=np.uint8)
            if buf.size > 0:
                img = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)
    except Exception:
        return None, "unreadable"

    if img is None or img.size == 0 or img.ndim != 2:
        return None, "unreadable"

    try:
        resized = cv2.resize(img, (32, 32), interpolation=cv2.INTER_AREA)
        dct = cv2.dct(np.float32(resized))
        low_freq = dct[:8, :8].flatten()
        ac_median = float(np.median(low_freq[1:]))
        bits = (low_freq > ac_median).astype(np.uint8)
        return bits, "ok"
    except Exception:
        return None, "unreadable"


def phash_distance(hash_a: np.ndarray, hash_b: np.ndarray) -> int:
    """Compute Hamming distance (0..64) between two 64-bit pHash arrays."""
    if hash_a.shape != (64,) or hash_b.shape != (64,):
        raise ValueError("pHash arrays must each have shape (64,).")
    return int(np.count_nonzero(hash_a != hash_b))


def _compare_screenshots(
    desktop_path: Optional[str],
    mobile_path: Optional[str],
    warnings: List[str],
) -> Tuple[Optional[int], Optional[float], bool, Dict[str, Any]]:
    d_path = (desktop_path or "").strip()
    m_path = (mobile_path or "").strip()

    if not d_path and not m_path:
        warnings.append("No screenshot paths provided; perceptual hash comparison skipped.")
        return None, None, False, {"status": "not_provided"}

    if not d_path or not m_path:
        missing_side = "desktop" if not d_path else "mobile"
        warnings.append(f"Screenshot path missing for {missing_side}; perceptual hash comparison skipped.")
        return None, None, True, {"status": f"missing_{missing_side}_path"}

    d_hash, d_status = compute_phash(d_path)
    m_hash, m_status = compute_phash(m_path)
    if d_hash is None or m_hash is None:
        parts = []
        if d_hash is None:
            parts.append(f"desktop={d_status} ('{d_path}')")
        if m_hash is None:
            parts.append(f"mobile={m_status} ('{m_path}')")
        warnings.append(f"Screenshot pHash unavailable ({', '.join(parts)}); degraded without image signal.")
        return None, None, True, {"status": "unavailable", "desktop_status": d_status, "mobile_status": m_status}

    dist = phash_distance(d_hash, m_hash)
    similarity = round(_clamp01(1.0 - dist / 64.0), 4)
    return dist, similarity, False, {
        "status": "computed",
        "desktop_status": d_status,
        "mobile_status": m_status,
        "distance": dist,
        "similarity": similarity,
    }


def compare_captures(
    desktop: Union[CaptureSnapshot, Dict[str, Any]],
    mobile: Union[CaptureSnapshot, Dict[str, Any]],
    *,
    config_path: Optional[str] = None,
) -> CloakingResult:
    """Compare desktop and mobile capture snapshots passively for cloaking signals."""
    config, warnings, degraded = load_cloaking_config(config_path)
    thresholds: Dict[str, float] = {k: float(v) for k, v in config["thresholds"].items()}
    weights: Dict[str, float] = {k: float(v) for k, v in config["weights"].items()}
    require_substantive: bool = bool(config["rules"]["require_substantive_signal"])
    substantive_signals: List[str] = list(config["rules"]["substantive_signals"])

    desktop_snap = _coerce_snapshot(desktop, "desktop")
    mobile_snap = _coerce_snapshot(mobile, "mobile")

    d_html, d_trunc, d_orig_len = _truncate_html(desktop_snap.html, "Desktop", warnings)
    m_html, m_trunc, m_orig_len = _truncate_html(mobile_snap.html, "Mobile", warnings)
    if d_trunc or m_trunc:
        degraded = True

    d_soup, d_parse_err = _parse_html(d_html, "desktop", warnings)
    m_soup, m_parse_err = _parse_html(m_html, "mobile", warnings)
    if d_parse_err or m_parse_err:
        degraded = True

    d_effective_url = (desktop_snap.final_url or desktop_snap.url or "").strip()
    m_effective_url = (mobile_snap.final_url or mobile_snap.url or "").strip()
    d_norm_url = normalize_url(d_effective_url)
    m_norm_url = normalize_url(m_effective_url)
    d_domain = extract_domain(d_effective_url)
    m_domain = extract_domain(m_effective_url)

    final_url_differs = bool(d_norm_url != m_norm_url) if (d_norm_url or m_norm_url) else False
    final_domain_differs = bool(d_domain != m_domain) if (d_domain or m_domain) else False

    # Visible text (use pre-populated value if present; otherwise extract passively from HTML).
    d_text = desktop_snap.visible_text.strip() if desktop_snap.visible_text and desktop_snap.visible_text.strip() else extract_visible_text(d_soup)
    m_text = mobile_snap.visible_text.strip() if mobile_snap.visible_text and mobile_snap.visible_text.strip() else extract_visible_text(m_soup)
    text_similarity, text_details = _compute_text_similarity(d_text, m_text)
    text_diff = round(_clamp01(1.0 - text_similarity), 4)

    # Forms (use pre-populated list if present; otherwise extract passively from HTML).
    d_forms = (
        [_normalize_form_entry(f, d_effective_url) for f in desktop_snap.forms if isinstance(f, dict)]
        if desktop_snap.forms
        else extract_forms(d_soup, d_effective_url)
    )
    m_forms = (
        [_normalize_form_entry(f, m_effective_url) for f in mobile_snap.forms if isinstance(f, dict)]
        if mobile_snap.forms
        else extract_forms(m_soup, m_effective_url)
    )
    form_diff_score, form_details = _compute_form_diff(d_forms, m_forms)

    # Payment elements (use pre-populated list if present; otherwise extract passively from HTML).
    d_payments = list(desktop_snap.payment_elements) if desktop_snap.payment_elements else extract_payment_elements(d_soup, d_text)
    m_payments = list(mobile_snap.payment_elements) if mobile_snap.payment_elements else extract_payment_elements(m_soup, m_text)
    payment_diff_score, payment_details = _compute_payment_diff(d_payments, m_payments)

    # Redirect chains.
    redirect_chain_diff_score, redirect_details = _compute_redirect_chain_diff(desktop_snap, mobile_snap)

    # Screenshot perceptual hash (OpenCV + NumPy only).
    phash_dist, phash_sim, shot_degraded, shot_details = _compare_screenshots(
        desktop_snap.screenshot_path,
        mobile_snap.screenshot_path,
        warnings,
    )
    if shot_degraded:
        degraded = True

    signal_values: Dict[str, float] = {
        "final_domain_differs": 1.0 if final_domain_differs else 0.0,
        "form_diff_score": form_diff_score,
        "payment_diff_score": payment_diff_score,
        "redirect_chain_diff_score": redirect_chain_diff_score,
        "text_diff": text_diff,
        "screenshot_phash": (phash_dist / 64.0) if phash_dist is not None else 0.0,
    }
    contributions = {
        key: round(weights.get(key, 0.0) * val, 4) for key, val in signal_values.items()
    }
    score = round(_clamp01(sum(contributions.values())), 4)

    # Evaluate rule thresholds.
    substantive_checks: Dict[str, bool] = {
        "final_domain_differs": final_domain_differs,
        "form_diff_score": form_diff_score >= thresholds["form_diff_flag"],
        "payment_diff_score": payment_diff_score >= thresholds["payment_diff_flag"],
        "redirect_chain_diff_score": redirect_chain_diff_score >= thresholds["redirect_chain_diff_flag"],
    }
    substantive_triggered = [sig for sig in substantive_signals if substantive_checks.get(sig, False)]

    triggered_rules: List[str] = []
    for sig in ("final_domain_differs", "form_diff_score", "payment_diff_score", "redirect_chain_diff_score"):
        if substantive_checks[sig]:
            triggered_rules.append(sig)
    if final_url_differs and not final_domain_differs:
        triggered_rules.append("final_url_differs")
    if text_diff >= thresholds["text_diff_alert"]:
        triggered_rules.append("text_diff_alert")
    if phash_dist is not None and phash_dist >= thresholds["phash_distance_flag"]:
        triggered_rules.append("phash_distance_flag")
    if score >= thresholds["combined_score_flag"]:
        triggered_rules.append("combined_score_flag")

    if require_substantive:
        cloaking_detected = bool(substantive_triggered)
    else:
        cloaking_detected = bool(substantive_triggered) or score >= thresholds["combined_score_flag"]

    # Plain-English reasons per signal.
    reasons: List[str] = []
    if final_domain_differs:
        reasons.append(
            f"Final domain differs between desktop ('{d_domain or 'none'}') and mobile ('{m_domain or 'none'}')."
        )
    elif final_url_differs:
        reasons.append(
            f"Final URL path/query differs on the same domain ('{d_norm_url}' vs '{m_norm_url}'); domain matches."
        )
    else:
        reasons.append("Normalized final URL and domain match across desktop and mobile.")

    if redirect_chain_diff_score >= thresholds["redirect_chain_diff_flag"]:
        reasons.append(
            f"Redirect chain differs materially (score {redirect_chain_diff_score:.2f} >= {thresholds['redirect_chain_diff_flag']:.2f}; "
            f"hops desktop={redirect_details['desktop_hop_count']} vs mobile={redirect_details['mobile_hop_count']})."
        )
    else:
        reasons.append(
            f"Redirect chain difference is below flag threshold (score {redirect_chain_diff_score:.2f} < {thresholds['redirect_chain_diff_flag']:.2f}; "
            f"hops desktop={redirect_details['desktop_hop_count']} vs mobile={redirect_details['mobile_hop_count']})."
        )

    if form_diff_score >= thresholds["form_diff_flag"]:
        sens_note = (
            f" Sensitive field asymmetry: {', '.join(form_details['sensitive_field_asymmetry'])}."
            if form_details["sensitive_field_asymmetry"]
            else ""
        )
        reasons.append(
            f"Forms differ materially (score {form_diff_score:.2f} >= {thresholds['form_diff_flag']:.2f}; "
            f"counts desktop={form_details['desktop_form_count']} vs mobile={form_details['mobile_form_count']}).{sens_note}"
        )
    else:
        reasons.append(
            f"Form difference is below flag threshold (score {form_diff_score:.2f} < {thresholds['form_diff_flag']:.2f}; "
            f"counts desktop={form_details['desktop_form_count']} vs mobile={form_details['mobile_form_count']})."
        )

    if payment_diff_score >= thresholds["payment_diff_flag"]:
        extra_bits: List[str] = []
        if payment_details["upi_id_mismatch"]:
            extra_bits.append(
                f"UPI IDs differ (desktop={payment_details['desktop_upi_ids']} vs mobile={payment_details['mobile_upi_ids']})"
            )
        elif payment_details["upi_amount_mismatch"]:
            extra_bits.append("UPI payment amount differs across user agents")
        if payment_details["desktop_gateways"] != payment_details["mobile_gateways"]:
            extra_bits.append(
                f"gateways differ (desktop={payment_details['desktop_gateways']} vs mobile={payment_details['mobile_gateways']})"
            )
        extra_str = f" Details: {'; '.join(extra_bits)}." if extra_bits else ""
        reasons.append(
            f"Payment elements differ materially (score {payment_diff_score:.2f} >= {thresholds['payment_diff_flag']:.2f}; "
            f"counts desktop={payment_details['desktop_payment_count']} vs mobile={payment_details['mobile_payment_count']}).{extra_str}"
        )
    else:
        reasons.append(
            f"Payment element difference is below flag threshold (score {payment_diff_score:.2f} < {thresholds['payment_diff_flag']:.2f}; "
            f"counts desktop={payment_details['desktop_payment_count']} vs mobile={payment_details['mobile_payment_count']})."
        )

    if text_diff >= thresholds["text_diff_alert"]:
        reasons.append(
            f"Supporting text similarity is low (similarity {text_similarity:.2f}, diff {text_diff:.2f} >= {thresholds['text_diff_alert']:.2f}); "
            "text differences alone never trigger cloaking."
        )
    else:
        reasons.append(
            f"Visible text is broadly consistent (similarity {text_similarity:.2f}, diff {text_diff:.2f} < {thresholds['text_diff_alert']:.2f})."
        )

    if phash_dist is not None and phash_sim is not None:
        if phash_dist >= thresholds["phash_distance_flag"]:
            reasons.append(
                f"Supporting screenshot pHash differs (distance {phash_dist}/64 >= {thresholds['phash_distance_flag']:.0f}, "
                f"similarity {phash_sim:.2f}); visual/layout differences alone never trigger cloaking."
            )
        else:
            reasons.append(
                f"Screenshot pHash is within tolerance (distance {phash_dist}/64 < {thresholds['phash_distance_flag']:.0f}, "
                f"similarity {phash_sim:.2f})."
            )
    else:
        reasons.append("Screenshot pHash unavailable; comparison proceeded without visual hash signal.")

    if cloaking_detected:
        reasons.append(
            f"Cloaking recommendation triggered by substantive signal(s) ({', '.join(substantive_triggered)}) "
            f"with combined weighted score {score:.2f}. Flag is a recommendation for officer review, not proof of fraud."
        )
    else:
        if require_substantive and (text_diff >= thresholds["text_diff_alert"] or (phash_dist is not None and phash_dist >= thresholds["phash_distance_flag"])):
            reasons.append(
                "No substantive domain, redirect-chain, form, or payment difference met threshold; "
                "layout/text/screenshot differences alone do NOT trigger cloaking under require_substantive_signal=true."
            )
        else:
            reasons.append(
                f"No cloaking rule triggered (combined weighted score {score:.2f}). Recommendation for officer review only."
            )

    # Confidence calculation (deterministic, conservative when degraded or empty).
    empty_inputs = not d_text and not m_text and not d_norm_url and not m_norm_url and not d_forms and not m_forms and not d_payments and not m_payments
    if empty_inputs:
        confidence = 0.20
        warnings.append("Both captures are empty; confidence reduced.")
    elif cloaking_detected:
        confidence = min(0.95, 0.50 + 0.30 * score + 0.05 * len(substantive_triggered))
    else:
        has_supporting_alert = text_diff >= thresholds["text_diff_alert"] or (
            phash_dist is not None and phash_dist >= thresholds["phash_distance_flag"]
        )
        confidence = 0.65 if has_supporting_alert else 0.88
    if degraded:
        confidence = max(0.10, confidence - 0.10)
    confidence = round(_clamp01(confidence), 4)

    features = CloakingFeatures(
        text_similarity=text_similarity,
        form_diff_score=form_diff_score,
        payment_diff_score=payment_diff_score,
        final_url_differs=final_url_differs,
        final_domain_differs=final_domain_differs,
        redirect_chain_diff_score=redirect_chain_diff_score,
        screenshot_phash_distance=phash_dist,
        screenshot_similarity=phash_sim,
        desktop_form_count=form_details["desktop_form_count"],
        mobile_form_count=form_details["mobile_form_count"],
        desktop_payment_count=payment_details["desktop_payment_count"],
        mobile_payment_count=payment_details["mobile_payment_count"],
        details={
            "config_version": config["version"],
            "require_substantive_signal": require_substantive,
            "substantive_signals_triggered": substantive_triggered,
            "html_lengths": {"desktop": d_orig_len, "mobile": m_orig_len},
            "normalized_urls": {"desktop": d_norm_url, "mobile": m_norm_url},
            "domains": {"desktop": d_domain, "mobile": m_domain},
            "text": text_details,
            "forms": form_details,
            "payment": payment_details,
            "redirect_chain": redirect_details,
            "screenshot": shot_details,
            "weights_used": weights,
            "signal_values": signal_values,
            "score_contributions": contributions,
        },
    )

    return CloakingResult(
        cloaking_detected=cloaking_detected,
        score=score,
        confidence=confidence,
        features=features,
        triggered_rules=triggered_rules,
        reasons=reasons,
        thresholds_used=thresholds,
        degraded=degraded,
        warnings=warnings,
        is_recommendation=True,
    )


def diff_user_agents(
    desktop_html: str,
    mobile_html: str,
    *,
    desktop_url: str = "",
    mobile_url: str = "",
    desktop_final_url: Optional[str] = None,
    mobile_final_url: Optional[str] = None,
    desktop_redirect_chain: Optional[List[str]] = None,
    mobile_redirect_chain: Optional[List[str]] = None,
    desktop_screenshot_path: Optional[str] = None,
    mobile_screenshot_path: Optional[str] = None,
    config_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Backward-compatible adapter matching ``backend.core.cloaking.diff_user_agents``.

    Returns legacy keys (``cloaking_detected``, ``desktop_len``, ``mobile_len``)
    alongside the full serialized :class:`CloakingResult` fields.
    """
    raw_desktop_len = len(desktop_html) if isinstance(desktop_html, str) else len(str(desktop_html or ""))
    raw_mobile_len = len(mobile_html) if isinstance(mobile_html, str) else len(str(mobile_html or ""))

    desktop_snap = CaptureSnapshot(
        url=desktop_url or "",
        final_url=desktop_final_url,
        redirect_chain=list(desktop_redirect_chain or []),
        user_agent="desktop",
        html=desktop_html if isinstance(desktop_html, str) else str(desktop_html or ""),
        screenshot_path=desktop_screenshot_path,
    )
    mobile_snap = CaptureSnapshot(
        url=mobile_url or desktop_url or "",
        final_url=mobile_final_url,
        redirect_chain=list(mobile_redirect_chain or []),
        user_agent="mobile",
        html=mobile_html if isinstance(mobile_html, str) else str(mobile_html or ""),
        screenshot_path=mobile_screenshot_path,
    )
    result = compare_captures(desktop_snap, mobile_snap, config_path=config_path)
    payload = result.model_dump()
    payload["desktop_len"] = raw_desktop_len
    payload["mobile_len"] = raw_mobile_len
    return payload
