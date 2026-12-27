"""M1 Hybrid Indicator Extraction (offline, local-first, zero outbound network).

Extraction order (strictly enforced):
1. Refang / normalise obfuscated indicators (``hxxps``, ``[.]``, ``(dot)``,
   ``[:]``, spaced URLs, defanged ``@``), preserving exact original spans.
2. Deterministic regex extractors over refanged text.
3. Tamil-digit normalisation (``\\u0be6-\\u0bef`` -> ``0-9``) + numeric/phone/
   payment/URL regex pass, preserving original ``raw_value`` and ``source_span``.
4. Optional LLM pass via ``backend.ai.llm_client.get_llm_client()`` using
   structured JSON-schema output (NEVER calls Ollama/Groq directly).
5. Schema + strict regex/type + grounding re-validation of EVERY LLM candidate.
6. Merge: structured-field and regex matches ALWAYS win on conflict; LLM only
   adds validated new candidates and records rejections explicitly.
"""
from __future__ import annotations

import csv
import json
import logging
import re
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple, Union
from urllib.parse import parse_qs, urlparse

from contracts.schemas import (
    ExtractionMethod,
    ExtractionResult,
    Indicator,
    IndicatorType,
)

logger = logging.getLogger(__name__)

_PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "extract_v1.txt"
MAX_LLM_INPUT_CHARS = 8000
MAX_FEW_SHOT_CHARS = 1500
_CONTEXT_PAD = 28

# ---------------------------------------------------------------------------
# Tamil digit table (\u0be6-\u0bef -> ASCII 0-9)
# ---------------------------------------------------------------------------
_TAMIL_DIGITS = str.maketrans("௦௧௨௩௪௫௬௭௮௯", "0123456789")
_TAMIL_DIGIT_RE = re.compile(r"[\u0be6-\u0bef]")

# ---------------------------------------------------------------------------
# Valid TLDs & excluded file extensions
# ---------------------------------------------------------------------------
_RESERVED_TLDS = {"example", "test", "invalid"}
_KNOWN_TLDS = _RESERVED_TLDS | {
    "com", "in", "org", "net", "edu", "gov", "mil", "int", "info", "biz",
    "co", "io", "ai", "me", "us", "uk", "de", "fr", "sg", "ae", "ru", "cn",
    "jp", "au", "ca", "nl", "eu", "cc", "ws", "tv", "fm", "ly", "gg", "to",
    "xyz", "top", "site", "online", "app", "dev", "shop", "store", "club",
    "vip", "live", "link", "click", "loan", "bank", "pay", "money", "finance",
    "tech", "page", "cloud", "support", "digital", "icu", "pro", "bet", "win",
    "life", "world", "news", "blog", "email", "space", "website", "fun", "press",
    "host", "network", "services", "solutions", "center", "today", "mobi",
    "tk", "ml", "ga", "cf", "gq", "pw", "buzz", "work", "rest", "surf", "uno",
    "cyou", "cfd", "sbs", "quest", "cam", "hair", "skin", "beauty",
}
_MULTI_PART_TLDS = (
    "co.in", "org.in", "net.in", "gov.in", "nic.in", "ac.in", "edu.in",
    "res.in", "firm.in", "gen.in", "ind.in", "co.uk", "org.uk", "gov.uk",
    "com.au", "com.sg", "co.jp",
)
_FILE_EXT_EXCLUDED = {
    "pdf", "png", "jpg", "jpeg", "gif", "webp", "bmp", "svg", "ico", "tif", "tiff",
    "csv", "xlsx", "xls", "doc", "docx", "ppt", "pptx", "txt", "rtf", "odt",
    "json", "yaml", "yml", "xml", "html", "htm", "css", "js", "ts", "jsx", "tsx",
    "py", "java", "go", "rs", "cpp", "c", "h", "sh", "bat", "ps1", "log", "md",
    "zip", "rar", "7z", "tar", "gz", "mp3", "mp4", "wav", "avi", "mov", "mkv",
    "apk", "exe", "dll", "msi", "bin", "iso", "db", "sqlite",
}

_KNOWN_UPI_HANDLES = {
    "okaxis", "okhdfcbank", "okicici", "oksbi", "okexample", "okdemo", "okpay",
    "ybl", "ibl", "axl", "paytm", "upi", "apl", "fbl", "sbi", "icici", "hdfc",
    "hdfcbank", "barodampay", "kotak", "indus", "jupiteraxis", "pingpay",
    "postbank", "freecharge", "ikwik", "airtel", "airtelpaymentsbank", "jio",
    "ptyes", "ptaxis", "pthdfc", "ptsbi", "yesbank", "yesbankltd", "mahb",
    "pnb", "cnrb", "unionbank", "ubi", "cbin", "indianbank", "idbi", "idfcfirst",
    "rbl", "federal", "kvb", "tmb", "sib", "equitas", "aubank", "bandhan",
    "slice", "sliceaxis", "niyo", "fam", "fampay", "naviaxis", "superyes",
    "waaxis", "wahdfcbank", "waicici", "wasbi",
}

_MESSAGING_DOMAINS = {"t.me", "telegram.me", "wa.me", "chat.whatsapp.com"}

# ---------------------------------------------------------------------------
# Compiled regex patterns
# ---------------------------------------------------------------------------
# Refanging patterns (applied with span mapping).
_SPACED_URL_RE = re.compile(
    r"(?i)\bh\s*(?:t\s*t|x\s*x)\s*p\s*(s?)\s*(?:\[:\]|:)\s*/\s*/\s*"
    r"([a-z0-9](?:[a-z0-9\-]*[a-z0-9])?"
    r"(?:\s*(?:\[\.\]|\(\.\)|\[dot\]|\(dot\)|\.)\s*[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?)+)"
    r"(?:\s*:\s*(\d{2,5}))?"
    r"((?:\s*/\s*[A-Za-z0-9_~:?#@!$&'*+=%\-](?:[A-Za-z0-9._~:?#@!$&'*+,;=%\-]*[A-Za-z0-9_~:?#@!$&'*+=%\-])?)*)"
)
_REFANG_SUBS: Tuple[Tuple[re.Pattern[str], Union[str, Callable[[re.Match[str]], str]]], ...] = (
    # Scheme refang (hxxps://, hxxp://, hxxps[:]//, etc.)
    (re.compile(r"(?i)\bhxxp(s?)(?:\[:\]|:)//"), lambda m: f"http{m.group(1).lower()}://"),
    (re.compile(r"(?i)\bhxxp(s?)(?:\[:\]|:)\[/\]\[/\]"), lambda m: f"http{m.group(1).lower()}://"),
    (re.compile(r"(?i)\bhttp(s?)\[:\]//"), lambda m: f"http{m.group(1).lower()}://"),
    (re.compile(r"(?i)\bhttp(s?):\[/\]\[/\]"), lambda m: f"http{m.group(1).lower()}://"),
    # Bracketed punctuation
    (re.compile(r"\[:\]"), ":"),
    (re.compile(r"\[/\]"), "/"),
    (re.compile(r"\[\.\]|\(\.\)"), "."),
    (re.compile(r"(?i)(?<=[a-z0-9\-])\s*(?:\[dot\]|\(dot\))\s*(?=[a-z0-9\-])"), "."),
    # Defanged '@'
    (re.compile(r"(?i)(?<=[a-z0-9.\-_])\s*(?:\[at\]|\(at\)|\[@\]|\(@\))\s*(?=[a-z0-9\-])"), "@"),
)

# Indicator extraction patterns (run on refanged / Tamil-normalised text).
_UPI_URI_RE = re.compile(r"(?i)\bupi://pay\?[^\s<>\"']+")
_TELEGRAM_URL_RE = re.compile(
    r"(?i)(?:https?://)?(?:www\.)?(?:t\.me|telegram\.me)/(?!\s)([A-Za-z0-9_+/]{3,80})"
)
_WHATSAPP_URL_RE = re.compile(
    r"(?i)(?:https?://)?(?:www\.)?(wa\.me/(\+?[0-9]{7,15})|chat\.whatsapp\.com/([A-Za-z0-9]{10,40}))"
)
_URL_RE = re.compile(
    r"(?i)\bhttps?://(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}"
    r"(?::\d{2,5})?(?:/[^\s<>\"']*)?"
)
_EMAIL_RE = re.compile(
    r"(?<![a-zA-Z0-9.\-_])[a-zA-Z0-9][a-zA-Z0-9.\-_+]{0,63}@"
    r"(?:[a-zA-Z0-9](?:[a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,24}(?![a-zA-Z0-9\-])"
)
_UPI_RE = re.compile(
    r"(?<![a-zA-Z0-9.\-_/@])[a-zA-Z0-9][a-zA-Z0-9.\-_]{1,255}@"
    r"[a-zA-Z][a-zA-Z0-9]{1,63}(?!\.[a-zA-Z0-9])(?![a-zA-Z0-9\-_])"
)
_PHONE_RE = re.compile(
    r"(?<![\w])(?:\+91[\-\s]?|91[\-\s])?([6-9]\d{4}[\-\s]?\d{5})(?!\d)"
)
_DOMAIN_RE = re.compile(
    r"(?i)(?<![a-z0-9\-_/@.])"
    r"((?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+([a-z]{2,24}))"
    r"(?![a-z0-9\-_])"
)
_HANDLE_RE = re.compile(
    r"(?<![a-zA-Z0-9.\-_/@])@([a-zA-Z][a-zA-Z0-9_]{2,31})(?!\.[a-zA-Z0-9])(?![a-zA-Z0-9_\-@])"
)
_CRYPTO_ETH_RE = re.compile(r"\b0x[a-fA-F0-9]{40}\b")
_CRYPTO_BTC_BECH32_RE = re.compile(r"\bbc1[qpzry9x8gf2tvdw0s3jn54khce6mua7l]{25,62}\b")
_CRYPTO_BTC_LEGACY_RE = re.compile(r"\b[13][a-km-zA-HJ-NP-Z1-9]{25,34}\b")
_CRYPTO_TRON_RE = re.compile(r"\bT[1-9A-HJ-NP-Za-km-z]{33}\b")
_PAYMENT_PREFIX_RE = re.compile(r"\b(?:pay|order)_[A-Za-z0-9]{10,24}\b")
_PAYMENT_LABELED_RE = re.compile(
    r"(?i)\b(?:utr|txn\s*id|transaction\s*id|payment\s*id|imps\s*ref|neft\s*ref|ref\s*(?:no|id|#))\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-]{7,29})\b"
)

# Context cues for routing @handles and phone numbers to Telegram / WhatsApp.
_TELEGRAM_CTX_RE = re.compile(r"(?i)(?:\btelegram\b|\btg\b|டெலிகிராம்)")
_WHATSAPP_CTX_RE = re.compile(r"(?i)(?:\bwhatsapp\b|\bwhats\s*app\b|\bwa\b|வாட்ஸ்அப்)")
_CRYPTO_CTX_RE = re.compile(r"(?i)\b(?:btc|bitcoin|eth|ethereum|usdt|trc20|erc20|crypto|wallet|tron)\b")

_TRAILING_URL_PUNCT = ".,;:!?)]}>'\"।"

_STRUCTURED_FIELD_MAP: Dict[str, IndicatorType] = {
    "url": IndicatorType.URL,
    "domain": IndicatorType.DOMAIN,
    "upi_id": IndicatorType.UPI_ID,
    "upi": IndicatorType.UPI_ID,
    "payment_id": IndicatorType.PAYMENT_ID,
    "phone": IndicatorType.PHONE,
    "email": IndicatorType.EMAIL,
    "telegram": IndicatorType.TELEGRAM,
    "whatsapp": IndicatorType.WHATSAPP,
    "social_handle": IndicatorType.SOCIAL_HANDLE,
    "crypto": IndicatorType.CRYPTO,
}
_NARRATIVE_FIELDS = ("narrative", "description", "text", "complaint_text")

_LLM_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "indicators": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "type": {
                        "type": "string",
                        "enum": [t.value for t in IndicatorType],
                    },
                    "value": {"type": "string"},
                    "source_span": {"type": "string"},
                    "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                    "reason": {"type": "string"},
                },
                "required": ["type", "value", "source_span", "confidence", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["indicators"],
    "additionalProperties": False,
}


# ---------------------------------------------------------------------------
# Span-mapped text normalisation (refanging + Tamil-digit conversion)
# ---------------------------------------------------------------------------
class _SpanMappedText:
    """Track per-character origin spans ``[start, end)`` through regex rewrites."""

    def __init__(self, text: str, starts: Optional[List[int]] = None, ends: Optional[List[int]] = None) -> None:
        self.text = text
        if starts is None or ends is None:
            self.starts = list(range(len(text)))
            self.ends = [i + 1 for i in range(len(text))]
        else:
            self.starts = starts
            self.ends = ends

    def sub(
        self,
        pattern: re.Pattern[str],
        repl: Union[str, Callable[[re.Match[str]], str]],
    ) -> int:
        out_chars: List[str] = []
        out_starts: List[int] = []
        out_ends: List[int] = []
        cursor = 0
        count = 0

        for match in pattern.finditer(self.text):
            ms, me = match.span()
            if ms > cursor:
                out_chars.append(self.text[cursor:ms])
                out_starts.extend(self.starts[cursor:ms])
                out_ends.extend(self.ends[cursor:ms])
            rep_text = repl(match) if callable(repl) else repl
            if rep_text:
                orig_s = self.starts[ms] if ms < len(self.starts) else 0
                orig_e = self.ends[me - 1] if me > ms and (me - 1) < len(self.ends) else orig_s
                out_chars.append(rep_text)
                out_starts.extend([orig_s] * len(rep_text))
                out_ends.extend([orig_e] * len(rep_text))
            cursor = me
            count += 1

        if cursor == 0:
            return 0
        if cursor < len(self.text):
            out_chars.append(self.text[cursor:])
            out_starts.extend(self.starts[cursor:])
            out_ends.extend(self.ends[cursor:])

        self.text = "".join(out_chars)
        self.starts = out_starts
        self.ends = out_ends
        return count

    def original_span(self, start: int, end: int) -> Tuple[int, int]:
        if not self.text or start >= end:
            return (0, 0)
        s = max(0, min(start, len(self.starts) - 1))
        e = max(s, min(end - 1, len(self.ends) - 1))
        return (self.starts[s], self.ends[e])

    def copy(self) -> "_SpanMappedText":
        return _SpanMappedText(self.text, list(self.starts), list(self.ends))


def _collapse_spaced_url(match: re.Match[str]) -> str:
    scheme = f"https://" if match.group(1) else "http://"
    host = re.sub(r"\s*(?:\[\.\]|\(\.\)|\[dot\]|\(dot\)|\.)\s*", ".", match.group(2), flags=re.IGNORECASE)
    host = re.sub(r"\s+", "", host).lower()
    port = f":{match.group(3)}" if match.group(3) else ""
    path = re.sub(r"\s+", "", match.group(4) or "")
    return f"{scheme}{host}{port}{path}"


def refang_text_with_spans(text: str) -> _SpanMappedText:
    """Refang defanged URLs, domains, and emails while preserving original spans."""
    mapped = _SpanMappedText(text)
    if not text:
        return mapped
    # Collapse spaced URLs first (e.g., "h t t p s : / / crypto-double . example / join").
    mapped.sub(_SPACED_URL_RE, _collapse_spaced_url)
    for pattern, repl in _REFANG_SUBS:
        mapped.sub(pattern, repl)
    return mapped


def refang_text(text: str) -> str:
    """Public helper returning refanged text."""
    return refang_text_with_spans(text).text


def normalise_tamil_digits(text: str) -> str:
    """Map Tamil digits ``\\u0be6-\\u0bef`` (௦-௯) to ASCII ``0-9``."""
    return text.translate(_TAMIL_DIGITS)


def _normalise_tamil_with_spans(mapped: _SpanMappedText) -> _SpanMappedText:
    out = mapped.copy()
    out.sub(_TAMIL_DIGIT_RE, lambda m: m.group(0).translate(_TAMIL_DIGITS))
    return out


# ---------------------------------------------------------------------------
# Helpers for span snippets, validation, and canonicalisation
# ---------------------------------------------------------------------------
def _make_source_span(original: str, start: int, end: int) -> str:
    if not original or start >= end:
        return original[:120].strip()
    lo = max(0, start - _CONTEXT_PAD)
    hi = min(len(original), end + _CONTEXT_PAD)
    # Snap outward edges to whitespace only slightly so raw value is always included verbatim.
    if lo > 0:
        space = original.rfind(" ", 0, lo)
        if space != -1 and (start - space) <= _CONTEXT_PAD + 16:
            lo = space + 1
    if hi < len(original):
        space = original.find(" ", hi)
        if space != -1 and (space - end) <= _CONTEXT_PAD + 16:
            hi = space
    return original[lo:hi].replace("\n", " ").strip()


def _strip_url_trailing(url: str) -> Tuple[str, int]:
    """Strip sentence-ending punctuation from a URL match and return trim length."""
    trimmed = url.rstrip(_TRAILING_URL_PUNCT)
    return trimmed, len(url) - len(trimmed)


def _extract_domain_from_url(url: str) -> Optional[str]:
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or "." not in host:
        return None
    if re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", host):
        return None
    return host


def _is_valid_domain(domain: str, *, allow_file_ext: bool = False) -> bool:
    d = domain.strip().lower().rstrip(".")
    if not d or len(d) > 253 or "." not in d or " " in d:
        return False
    if d.startswith(".") or d.startswith("-") or ".." in d:
        return False
    labels = d.split(".")
    if any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?", lbl) for lbl in labels):
        return False
    tld = labels[-1]
    if tld.isdigit():
        return False
    # Exclude common filenames unless explicitly inside a scheme-prefixed URL.
    if not allow_file_ext and tld in _FILE_EXT_EXCLUDED:
        # Allow two-label rare cases? No — filenames like report.pdf/archive.zip must be excluded.
        return False
    if any(d.endswith(f".{mt}") for mt in _MULTI_PART_TLDS):
        return True
    return tld in _KNOWN_TLDS


def _normalise_phone(raw_match: str) -> Optional[str]:
    compact = re.sub(r"[\s\-()]", "", normalise_tamil_digits(raw_match))
    if compact.startswith("+91") and len(compact) == 13 and compact[3] in "6789" and compact[3:].isdigit():
        return compact
    if compact.startswith("91") and len(compact) == 12 and compact[2] in "6789" and compact[2:].isdigit():
        return f"+{compact}"
    if len(compact) == 10 and compact[0] in "6789" and compact.isdigit():
        return compact
    return None


def _phone_dedup_key(val: str) -> str:
    digits = re.sub(r"\D", "", val)
    return digits[-10:] if len(digits) >= 10 else digits


def _canonical_url(url: str) -> str:
    cleaned = _strip_url_trailing(url.strip())[0]
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return cleaned.lower()
    if not parsed.scheme or not parsed.netloc:
        return cleaned.lower()
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    path = parsed.path or ""
    out = f"{scheme}://{netloc}{path}"
    if parsed.query:
        out += f"?{parsed.query}"
    if parsed.fragment:
        out += f"#{parsed.fragment}"
    return out


def _canonical_key(ind_type: IndicatorType, value: str) -> Tuple[str, str]:
    v = value.strip()
    if ind_type == IndicatorType.PHONE:
        return (ind_type.value, _phone_dedup_key(v))
    if ind_type == IndicatorType.WHATSAPP:
        if v.lower().startswith("wa.me/"):
            return (ind_type.value, v.lower())
        digits = re.sub(r"\D", "", v)
        if len(digits) >= 10:
            return (ind_type.value, digits[-10:])
        return (ind_type.value, v.lower())
    if ind_type == IndicatorType.URL:
        return (ind_type.value, _canonical_url(v))
    if ind_type in (
        IndicatorType.DOMAIN,
        IndicatorType.EMAIL,
        IndicatorType.UPI_ID,
        IndicatorType.TELEGRAM,
        IndicatorType.SOCIAL_HANDLE,
        IndicatorType.PAYMENT_ID,
    ):
        return (ind_type.value, v.lower())
    if ind_type == IndicatorType.CRYPTO:
        if v.lower().startswith(("0x", "bc1")):
            return (ind_type.value, v.lower())
        return (ind_type.value, v)
    return (ind_type.value, v.lower())


def _overlaps(span: Tuple[int, int], occupied: Sequence[Tuple[int, int]]) -> bool:
    s, e = span
    return any(s < oe and e > os for os, oe in occupied)


def _has_near_context(text: str, start: int, end: int, pattern: re.Pattern[str], window: int = 45) -> bool:
    lo = max(0, start - window)
    hi = min(len(text), end + window)
    return bool(pattern.search(text[lo:hi]))


def _has_mixed_alnum(token: str) -> bool:
    has_digit = any(ch.isdigit() for ch in token)
    has_upper = any(ch.isupper() for ch in token)
    has_lower = any(ch.islower() for ch in token)
    return sum((has_digit, has_upper, has_lower)) >= 2


# ---------------------------------------------------------------------------
# Strict candidate validator (used for LLM re-validation & structured fields)
# ---------------------------------------------------------------------------
def _validate_and_normalise_candidate(ind_type: IndicatorType, raw_value: str) -> Tuple[bool, str, str]:
    """Validate a candidate value strictly against its indicator type regex/rules.

    Returns ``(is_valid, normalised_value, rejection_reason)``.
    """
    val = normalise_tamil_digits(refang_text(raw_value.strip()))
    if not val:
        return False, "", "empty_value"

    if ind_type == IndicatorType.URL:
        val, _ = _strip_url_trailing(val)
        m = _URL_RE.fullmatch(val)
        if not m:
            return False, val, "invalid_url_format"
        host = _extract_domain_from_url(val)
        if not host or host in _MESSAGING_DOMAINS:
            return False, val, "messaging_or_invalid_url_host"
        return True, _canonical_url(val), ""

    if ind_type == IndicatorType.DOMAIN:
        d = val.lower().rstrip(".")
        if d in _MESSAGING_DOMAINS:
            return False, d, "messaging_domain_excluded"
        if not _is_valid_domain(d):
            return False, d, "invalid_domain_or_filename"
        return True, d, ""

    if ind_type == IndicatorType.EMAIL:
        e = val.rstrip(".,;:")
        if not _EMAIL_RE.fullmatch(e):
            return False, e, "invalid_email_format"
        domain = e.split("@", 1)[1].lower()
        if not _is_valid_domain(domain, allow_file_ext=True):
            return False, e, "invalid_email_domain"
        return True, e.lower(), ""

    if ind_type == IndicatorType.UPI_ID:
        u = val.rstrip(".,;:")
        if "@" not in u:
            return False, u, "missing_at_in_upi"
        if _EMAIL_RE.fullmatch(u) or "." in u.split("@", 1)[1]:
            return False, u, "looks_like_email_not_upi"
        if not _UPI_RE.fullmatch(u):
            return False, u, "invalid_upi_format"
        return True, u.lower(), ""

    if ind_type == IndicatorType.PHONE:
        norm = _normalise_phone(val)
        if not norm:
            return False, val, "invalid_indian_phone"
        return True, norm, ""

    if ind_type == IndicatorType.TELEGRAM:
        cleaned = re.sub(r"(?i)^https?://(?:www\.)?", "", val.rstrip(_TRAILING_URL_PUNCT))
        if re.fullmatch(r"(?i)(?:t\.me|telegram\.me)/[A-Za-z0-9_+/]{3,80}", cleaned):
            return True, cleaned.lower(), ""
        if re.fullmatch(r"@[a-zA-Z][a-zA-Z0-9_]{2,31}", cleaned):
            return True, cleaned.lower(), ""
        return False, val, "invalid_telegram_handle_or_link"

    if ind_type == IndicatorType.WHATSAPP:
        cleaned = re.sub(r"(?i)^https?://(?:www\.)?", "", val.rstrip(_TRAILING_URL_PUNCT))
        if re.fullmatch(r"(?i)wa\.me/\+?\d{7,15}", cleaned):
            return True, cleaned.lower(), ""
        if re.fullmatch(r"(?i)chat\.whatsapp\.com/[A-Za-z0-9]{10,40}", cleaned):
            return True, cleaned, ""
        norm = _normalise_phone(cleaned)
        if norm:
            return True, norm, ""
        return False, val, "invalid_whatsapp_link_or_phone"

    if ind_type == IndicatorType.SOCIAL_HANDLE:
        if re.fullmatch(r"@[a-zA-Z][a-zA-Z0-9_]{2,31}", val):
            return True, val.lower(), ""
        return False, val, "invalid_social_handle"

    if ind_type == IndicatorType.CRYPTO:
        if _CRYPTO_ETH_RE.fullmatch(val) or _CRYPTO_BTC_BECH32_RE.fullmatch(val.lower()):
            return True, val.lower(), ""
        if (_CRYPTO_BTC_LEGACY_RE.fullmatch(val) or _CRYPTO_TRON_RE.fullmatch(val)) and _has_mixed_alnum(val):
            return True, val, ""
        return False, val, "invalid_crypto_address"

    if ind_type == IndicatorType.PAYMENT_ID:
        if _PAYMENT_PREFIX_RE.fullmatch(val):
            return True, val, ""
        if re.fullmatch(r"[A-Z0-9][A-Z0-9\-]{7,29}", val, flags=re.IGNORECASE) and any(ch.isdigit() for ch in val):
            return True, val, ""
        return False, val, "invalid_payment_id"

    # IndicatorType.OTHER — must be compact, non-sentence, non-empty.
    if len(val) < 3 or len(val) > 200 or "\n" in val:
        return False, val, "invalid_other_indicator"
    return True, val, ""


# ---------------------------------------------------------------------------
# Deduplication / merge registry
# ---------------------------------------------------------------------------
class _IndicatorCollector:
    """Deterministic registry keeping structured/regex priority over LLM."""

    def __init__(self) -> None:
        self.items: List[Indicator] = []
        self._by_key: Dict[Tuple[str, str], int] = {}
        self.regex_keys: set[Tuple[str, str]] = set()
        self.regex_values_lower: set[str] = set()
        self.email_locals_and_full: set[str] = set()

    def add(self, indicator: Indicator, *, authoritative: bool = True) -> bool:
        key = _canonical_key(indicator.type, indicator.value)
        if key in self._by_key:
            idx = self._by_key[key]
            existing = self.items[idx]
            # Upgrade phone specificity (e.g., 9000000101 -> +919000000101) without duplicating.
            if (
                authoritative
                and indicator.type == IndicatorType.PHONE
                and indicator.value.startswith("+91")
                and not existing.value.startswith("+91")
            ):
                indicator.reasons = list(dict.fromkeys(existing.reasons + indicator.reasons))
                self.items[idx] = indicator
                return True
            # Append new context reasons without overriding authoritative metadata.
            if authoritative and existing.method == ExtractionMethod.LLM:
                self.items[idx] = indicator
                self.regex_keys.add(key)
                self.regex_values_lower.add(indicator.value.lower())
                return True
            if indicator.field_name and not existing.field_name:
                existing.field_name = indicator.field_name
            for r in indicator.reasons:
                if r not in existing.reasons:
                    existing.reasons.append(r)
            if indicator.method == ExtractionMethod.STRUCTURED_FIELD and existing.method == ExtractionMethod.REGEX:
                # Keep original provenance; note structured confirmation.
                if "confirmed_by_structured_field" not in existing.reasons:
                    existing.reasons.append("confirmed_by_structured_field")
            return False

        self._by_key[key] = len(self.items)
        self.items.append(indicator)
        if authoritative:
            self.regex_keys.add(key)
            self.regex_values_lower.add(indicator.value.lower())
            if indicator.type == IndicatorType.EMAIL:
                em_low = indicator.value.lower()
                local_part, dom_part = em_low.split("@", 1)
                self.email_locals_and_full.add(em_low)
                self.email_locals_and_full.add(f"{local_part}@{dom_part.split('.', 1)[0]}")
                self.email_locals_and_full.add(em_low.rsplit(".", 1)[0])
        return True

    def conflicts_with_authoritative(self, ind_type: IndicatorType, value: str) -> Optional[str]:
        key = _canonical_key(ind_type, value)
        if key in self.regex_keys:
            return "duplicate_of_regex"
        v_low = value.lower()
        if ind_type == IndicatorType.UPI_ID and v_low in self.email_locals_and_full:
            return "conflict_regex_email_wins"
        if v_low in self.regex_values_lower:
            # Allow same phone number to appear as both phone and whatsapp? Not from LLM if regex owns it.
            return "conflict_regex_wins"
        # Prevent LLM from adding a messaging URL as url or domain.
        for existing in self.items:
            if existing.method == ExtractionMethod.LLM:
                continue
            if existing.type == IndicatorType.TELEGRAM and ind_type in (IndicatorType.URL, IndicatorType.DOMAIN):
                if existing.value.lower() in v_low or v_low in existing.value.lower():
                    return "conflict_regex_telegram_wins"
            if existing.type == IndicatorType.WHATSAPP and ind_type in (IndicatorType.URL, IndicatorType.DOMAIN):
                if existing.value.lower() in v_low or v_low in existing.value.lower():
                    return "conflict_regex_whatsapp_wins"
        return None


# ---------------------------------------------------------------------------
# Deterministic regex passes (Stage 2: refanged, Stage 3: Tamil-digit norm)
# ---------------------------------------------------------------------------
def _run_regex_pass_refanged(
    original_text: str,
    refanged: _SpanMappedText,
    collector: _IndicatorCollector,
    *,
    field_name: Optional[str],
    via_ocr: bool,
) -> List[Tuple[int, int]]:
    """Run deterministic regex extractors on refanged text (before Tamil-digit norm)."""
    txt = refanged.text
    occupied: List[Tuple[int, int]] = []

    def _add(
        ind_type: IndicatorType,
        value: str,
        ms: int,
        me: int,
        confidence: float,
        reasons: List[str],
        *,
        mark_occupied: bool = True,
    ) -> None:
        orig_s, orig_e = refanged.original_span(ms, me)
        raw_val = original_text[orig_s:orig_e]
        if not raw_val:
            raw_val = value
        span_ctx = _make_source_span(original_text, orig_s, orig_e)
        final_reasons = list(reasons)
        if raw_val.strip().lower() != value.strip().lower() and ind_type in (
            IndicatorType.URL, IndicatorType.DOMAIN, IndicatorType.EMAIL,
        ):
            if "defanged_normalised" not in final_reasons:
                final_reasons.append("defanged_normalised")
        if via_ocr and "extracted_from_ocr_text" not in final_reasons:
            final_reasons.append("extracted_from_ocr_text")
        meta: Dict[str, Any] = {}
        if via_ocr:
            meta["via_ocr"] = True
        collector.add(
            Indicator(
                type=ind_type,
                value=value,
                confidence=round(min(max(confidence, 0.0), 1.0), 3),
                source="regex",
                raw_value=raw_val,
                source_span=span_ctx,
                span_start=orig_s,
                span_end=orig_e,
                method=ExtractionMethod.REGEX,
                field_name=field_name,
                reasons=final_reasons,
                is_recommendation=True,
                metadata=meta,
            ),
            authoritative=True,
        )
        if mark_occupied:
            occupied.append((ms, me))

    # 1. UPI deep links (upi://pay?pa=...) — extract pa as UPI_ID and occupy link.
    for m in _UPI_URI_RE.finditer(txt):
        ms, me = m.span()
        trimmed, trim_len = _strip_url_trailing(m.group(0))
        me -= trim_len
        try:
            qs = parse_qs(urlparse(trimmed).query, keep_blank_values=False)
            pa_vals = qs.get("pa") or qs.get("PA") or []
            for pa in pa_vals:
                ok, norm_upi, _ = _validate_and_normalise_candidate(IndicatorType.UPI_ID, pa)
                if ok:
                    _add(
                        IndicatorType.UPI_ID,
                        norm_upi,
                        ms,
                        me,
                        0.98,
                        ["extracted from upi://pay pa parameter"],
                    )
        except ValueError:
            pass
        occupied.append((ms, me))

    # 2. Telegram links (t.me/..., telegram.me/...) — do NOT also emit as url/domain.
    for m in _TELEGRAM_URL_RE.finditer(txt):
        ms, me = m.span()
        if _overlaps((ms, me), occupied):
            continue
        raw_full = m.group(0)
        trimmed, trim_len = _strip_url_trailing(raw_full)
        me -= trim_len
        norm = re.sub(r"(?i)^https?://(?:www\.)?", "", trimmed).lower()
        _add(IndicatorType.TELEGRAM, norm, ms, me, 0.96, ["matched telegram invite/channel link"])

    # 3. WhatsApp links (wa.me/..., chat.whatsapp.com/...) — do NOT also emit as url/domain.
    for m in _WHATSAPP_URL_RE.finditer(txt):
        ms, me = m.span()
        if _overlaps((ms, me), occupied):
            continue
        raw_full = m.group(0)
        trimmed, trim_len = _strip_url_trailing(raw_full)
        me -= trim_len
        norm = re.sub(r"(?i)^https?://(?:www\.)?", "", trimmed)
        if norm.lower().startswith("wa.me/"):
            norm = norm.lower()
        _add(IndicatorType.WHATSAPP, norm, ms, me, 0.96, ["matched whatsapp direct/invite link"])

    # 4. Web URLs (http/https) + derive Domain indicator from host.
    for m in _URL_RE.finditer(txt):
        ms, me = m.span()
        if _overlaps((ms, me), occupied):
            continue
        trimmed, trim_len = _strip_url_trailing(m.group(0))
        me -= trim_len
        norm_url = _canonical_url(trimmed)
        host = _extract_domain_from_url(norm_url)
        if not host:
            continue
        if host in _MESSAGING_DOMAINS:
            continue
        _add(IndicatorType.URL, norm_url, ms, me, 0.96, ["matched http/https URL pattern"])
        _add(
            IndicatorType.DOMAIN,
            host,
            ms,
            me,
            0.95,
            ["derived hostname from extracted URL"],
            mark_occupied=False,
        )

    # 5. Emails FIRST (before UPI and standalone domains so user@gmail.com never leaks).
    for m in _EMAIL_RE.finditer(txt):
        ms, me = m.span()
        if _overlaps((ms, me), occupied):
            continue
        email = m.group(0).rstrip(".,;:").lower()
        domain = email.split("@", 1)[1]
        if not _is_valid_domain(domain, allow_file_ext=True):
            continue
        _add(IndicatorType.EMAIL, email, ms, me, 0.96, ["matched email address with dot-TLD domain"])

    # 6. UPI IDs (strictly separated from emails).
    for m in _UPI_RE.finditer(txt):
        ms, me = m.span()
        if _overlaps((ms, me), occupied):
            continue
        upi = m.group(0).rstrip(".,;:").lower()
        handle = upi.split("@", 1)[1]
        if "." in handle:
            continue
        is_known = handle in _KNOWN_UPI_HANDLES or handle.startswith("ok")
        conf = 0.95 if is_known else 0.80
        reason = (
            f"matched UPI VPA handle '@{handle}' (known/ok-prefix PSP pattern)"
            if is_known
            else f"matched UPI-shaped handle '@{handle}' with no domain dot"
        )
        _add(IndicatorType.UPI_ID, upi, ms, me, conf, [reason])

    # 7. Standalone domains / typosquats (exclude email domains, filenames, messaging shorteners).
    for m in _DOMAIN_RE.finditer(txt):
        ms, me = m.span()
        if _overlaps((ms, me), occupied):
            continue
        domain = m.group(1).lower().rstrip(".")
        if domain in _MESSAGING_DOMAINS:
            continue
        if not _is_valid_domain(domain, allow_file_ext=False):
            continue
        _add(
            IndicatorType.DOMAIN,
            domain,
            ms,
            me,
            0.90,
            ["matched standalone domain/typosquat pattern"],
        )

    # 8. @handles -> Telegram if Telegram context nearby, else Social Handle.
    for m in _HANDLE_RE.finditer(txt):
        ms, me = m.span()
        if _overlaps((ms, me), occupied):
            continue
        handle = m.group(0).lower()
        if _has_near_context(txt, ms, me, _TELEGRAM_CTX_RE):
            _add(
                IndicatorType.TELEGRAM,
                handle,
                ms,
                me,
                0.90,
                ["matched @handle with nearby Telegram context"],
            )
        else:
            _add(
                IndicatorType.SOCIAL_HANDLE,
                handle,
                ms,
                me,
                0.85,
                ["matched @handle social media pattern"],
            )

    # 9. Crypto addresses (ETH/EVM, BTC bech32, BTC legacy/TRON with mixed chars/context).
    for m in _CRYPTO_ETH_RE.finditer(txt):
        ms, me = m.span()
        if not _overlaps((ms, me), occupied):
            _add(IndicatorType.CRYPTO, m.group(0).lower(), ms, me, 0.94, ["matched EVM 0x wallet address"])
    for m in _CRYPTO_BTC_BECH32_RE.finditer(txt):
        ms, me = m.span()
        if not _overlaps((ms, me), occupied):
            _add(IndicatorType.CRYPTO, m.group(0).lower(), ms, me, 0.94, ["matched BTC bech32 wallet address"])
    for m in _CRYPTO_BTC_LEGACY_RE.finditer(txt):
        ms, me = m.span()
        val = m.group(0)
        if not _overlaps((ms, me), occupied) and _has_mixed_alnum(val):
            conf = 0.90 if _has_near_context(txt, ms, me, _CRYPTO_CTX_RE) else 0.72
            _add(IndicatorType.CRYPTO, val, ms, me, conf, ["matched BTC legacy base58 pattern"])
    for m in _CRYPTO_TRON_RE.finditer(txt):
        ms, me = m.span()
        val = m.group(0)
        if not _overlaps((ms, me), occupied) and _has_mixed_alnum(val) and _has_near_context(txt, ms, me, _CRYPTO_CTX_RE):
            _add(IndicatorType.CRYPTO, val, ms, me, 0.88, ["matched TRON TRC20 wallet pattern with crypto context"])

    # 10. Payment / UTR / order IDs.
    for m in _PAYMENT_PREFIX_RE.finditer(txt):
        ms, me = m.span()
        if not _overlaps((ms, me), occupied):
            _add(IndicatorType.PAYMENT_ID, m.group(0), ms, me, 0.92, ["matched gateway payment/order ID pattern"])
    for m in _PAYMENT_LABELED_RE.finditer(txt):
        ms, me = m.span(1)
        val = m.group(1)
        if not _overlaps((ms, me), occupied) and any(ch.isdigit() for ch in val):
            _add(IndicatorType.PAYMENT_ID, val, ms, me, 0.88, ["matched labeled transaction/UTR/reference ID"])

    return occupied


def _run_regex_pass_tamil_normalised(
    original_text: str,
    normalised: _SpanMappedText,
    occupied: List[Tuple[int, int]],
    collector: _IndicatorCollector,
    *,
    field_name: Optional[str],
    via_ocr: bool,
) -> None:
    """Stage 3: extract phone/whatsapp/payment patterns after Tamil-digit normalisation."""
    txt = normalised.text
    for m in _PHONE_RE.finditer(txt):
        ms, me = m.span()
        if _overlaps((ms, me), occupied):
            continue
        norm_phone = _normalise_phone(m.group(0))
        if not norm_phone:
            continue
        orig_s, orig_e = normalised.original_span(ms, me)
        raw_val = original_text[orig_s:orig_e]
        used_tamil = bool(_TAMIL_DIGIT_RE.search(raw_val))
        reasons = ["matched Indian mobile phone pattern"]
        if used_tamil:
            reasons.append("tamil_digits_normalised")
        if via_ocr:
            reasons.append("extracted_from_ocr_text")
        meta: Dict[str, Any] = {}
        if used_tamil:
            meta["tamil_digits"] = True
        if via_ocr:
            meta["via_ocr"] = True
        span_ctx = _make_source_span(original_text, orig_s, orig_e)
        collector.add(
            Indicator(
                type=IndicatorType.PHONE,
                value=norm_phone,
                confidence=0.95 if not used_tamil else 0.94,
                source="regex",
                raw_value=raw_val,
                source_span=span_ctx,
                span_start=orig_s,
                span_end=orig_e,
                method=ExtractionMethod.REGEX,
                field_name=field_name,
                reasons=list(reasons),
                is_recommendation=True,
                metadata=dict(meta),
            ),
            authoritative=True,
        )
        if _has_near_context(txt, ms, me, _WHATSAPP_CTX_RE, window=40):
            wa_reasons = ["matched phone number with nearby WhatsApp context"]
            if used_tamil:
                wa_reasons.append("tamil_digits_normalised")
            if via_ocr:
                wa_reasons.append("extracted_from_ocr_text")
            collector.add(
                Indicator(
                    type=IndicatorType.WHATSAPP,
                    value=norm_phone,
                    confidence=0.90,
                    source="regex",
                    raw_value=raw_val,
                    source_span=span_ctx,
                    span_start=orig_s,
                    span_end=orig_e,
                    method=ExtractionMethod.REGEX,
                    field_name=field_name,
                    reasons=wa_reasons,
                    is_recommendation=True,
                    metadata=dict(meta),
                ),
                authoritative=True,
            )
        occupied.append((ms, me))

    # Catch WhatsApp links (e.g., wa.me/<tamil digits>) after Tamil-digit normalisation.
    for m in _WHATSAPP_URL_RE.finditer(txt):
        ms, me = m.span()
        if _overlaps((ms, me), occupied):
            continue
        raw_full = m.group(0)
        trimmed, trim_len = _strip_url_trailing(raw_full)
        me -= trim_len
        orig_s, orig_e = normalised.original_span(ms, me)
        raw_val = original_text[orig_s:orig_e]
        used_tamil = bool(_TAMIL_DIGIT_RE.search(raw_val))
        if not used_tamil:
            continue
        norm = re.sub(r"(?i)^https?://(?:www\.)?", "", trimmed)
        if norm.lower().startswith("wa.me/"):
            norm = norm.lower()
        reasons = ["matched whatsapp direct/invite link", "tamil_digits_normalised"]
        if via_ocr:
            reasons.append("extracted_from_ocr_text")
        collector.add(
            Indicator(
                type=IndicatorType.WHATSAPP,
                value=norm,
                confidence=0.95,
                source="regex",
                raw_value=raw_val,
                source_span=_make_source_span(original_text, orig_s, orig_e),
                span_start=orig_s,
                span_end=orig_e,
                method=ExtractionMethod.REGEX,
                field_name=field_name,
                reasons=reasons,
                is_recommendation=True,
                metadata={"tamil_digits": True, **({"via_ocr": True} if via_ocr else {})},
            ),
            authoritative=True,
        )
        occupied.append((ms, me))

    # Catch labeled payment/UTR IDs written with Tamil digits.
    for m in _PAYMENT_LABELED_RE.finditer(txt):
        ms, me = m.span(1)
        val = m.group(1)
        if _overlaps((ms, me), occupied) or not any(ch.isdigit() for ch in val):
            continue
        orig_s, orig_e = normalised.original_span(ms, me)
        raw_val = original_text[orig_s:orig_e]
        used_tamil = bool(_TAMIL_DIGIT_RE.search(raw_val))
        if not used_tamil:
            continue
        reasons = ["matched labeled transaction/UTR/reference ID", "tamil_digits_normalised"]
        if via_ocr:
            reasons.append("extracted_from_ocr_text")
        collector.add(
            Indicator(
                type=IndicatorType.PAYMENT_ID,
                value=val,
                confidence=0.88,
                source="regex",
                raw_value=raw_val,
                source_span=_make_source_span(original_text, orig_s, orig_e),
                span_start=orig_s,
                span_end=orig_e,
                method=ExtractionMethod.REGEX,
                field_name=field_name,
                reasons=reasons,
                is_recommendation=True,
                metadata={"tamil_digits": True, **({"via_ocr": True} if via_ocr else {})},
            ),
            authoritative=True,
        )


# ---------------------------------------------------------------------------
# LLM prompt loading, few-shot formatting, invocation & re-validation
# ---------------------------------------------------------------------------
def _load_prompt_template() -> str:
    try:
        return _PROMPT_PATH.read_text(encoding="utf-8").strip()
    except OSError:
        return (
            "Extract ONLY cybercrime indicators grounded verbatim in the complaint text. "
            "Separate emails (dot-TLD after @) from UPI IDs (no dot after @). "
            "Return JSON matching the schema with exact source_span."
        )


def _format_few_shot(examples: Optional[Sequence[Any]]) -> str:
    if not examples:
        return ""
    lines: List[str] = [
        "Officer-labelled reference examples (context only, never ground-truth proof):"
    ]
    total = len(lines[0])
    for idx, item in enumerate(examples[:5], start=1):
        ex = item.get("example", item) if isinstance(item, dict) else item
        if hasattr(ex, "model_dump"):
            ex_dict = ex.model_dump()
        elif isinstance(ex, dict):
            ex_dict = ex
        else:
            continue
        decision = str(ex_dict.get("decision", ""))
        if hasattr(ex_dict.get("decision"), "value"):
            decision = ex_dict["decision"].value
        narrative = str(ex_dict.get("narrative", ""))[:220].replace("\n", " ")
        upis = ", ".join(str(x) for x in (ex_dict.get("upi_ids") or [])[:4])
        domains = ", ".join(str(x) for x in (ex_dict.get("domains") or [])[:4])
        snippet = f"[{idx}] ({decision}) {narrative}"
        if upis:
            snippet += f" | UPI: {upis}"
        if domains:
            snippet += f" | Domains: {domains}"
        if total + len(snippet) + 1 > MAX_FEW_SHOT_CHARS:
            break
        lines.append(snippet)
        total += len(snippet) + 1
    return "\n".join(lines) if len(lines) > 1 else ""


def _value_grounded_in(
    haystack_norm_ws: str,
    ind_type: IndicatorType,
    normalised_value: str,
) -> bool:
    """Verify ``normalised_value`` itself is present in a refanged+Tamil-normalised haystack."""
    val_low = normalised_value.lower()
    if not val_low or not haystack_norm_ws:
        return False
    if val_low in haystack_norm_ws:
        return True
    if ind_type in (IndicatorType.PHONE, IndicatorType.WHATSAPP):
        val_digits = re.sub(r"\D", "", val_low)
        if len(val_digits) >= 10 and val_digits[-10:] in re.sub(r"\D", "", haystack_norm_ws):
            return True
    if ind_type == IndicatorType.URL:
        host = _extract_domain_from_url(normalised_value)
        if host and val_low.replace("https://", "").replace("http://", "") in haystack_norm_ws:
            return True
        return False
    if ind_type == IndicatorType.DOMAIN:
        return val_low in haystack_norm_ws
    return False


def _is_grounded_in_text(
    source_span: str,
    ind_type: IndicatorType,
    normalised_value: str,
    original_text: str,
    normalised_text: str,
) -> bool:
    """Require BOTH that ``source_span`` occurs in text AND that the value lies inside it.

    When ``source_span`` is empty, require ``normalised_value`` itself to occur in
    the refanged+Tamil-normalised source text. Prevents prompt-injected or
    hallucinating LLMs from pairing a fake indicator with an unrelated real word.
    """
    orig_ws = " ".join(original_text.lower().split())
    norm_ws = " ".join(normalised_text.lower().split())
    span_ws = " ".join(source_span.lower().split())
    if span_ws:
        if span_ws not in orig_ws and span_ws not in norm_ws:
            return False
        span_norm_ws = " ".join(normalise_tamil_digits(refang_text(source_span)).lower().split())
        if not _value_grounded_in(span_norm_ws, ind_type, normalised_value):
            return False
        return True
    return _value_grounded_in(norm_ws, ind_type, normalised_value)


def _run_llm_pass(
    original_text: str,
    normalised_text: str,
    collector: _IndicatorCollector,
    *,
    few_shot_examples: Optional[Sequence[Any]],
    field_name: Optional[str],
    via_ocr: bool,
    llm_client: Any,
    warnings: List[str],
    rejected: List[Dict[str, Any]],
) -> Tuple[bool, Optional[str], bool, Optional[str]]:
    """Run Stage 4-6 LLM extraction, validation, and non-overriding merge.

    Returns ``(llm_used, llm_model, degraded, degradation_reason)``.
    """
    client = llm_client
    if client is None:
        try:
            from backend.ai.llm_client import get_llm_client

            client = get_llm_client()
        except Exception as exc:
            reason = f"llm_init_failed:{type(exc).__name__}:{exc}"
            warnings.append(f"LLM client unavailable ({reason}); using regex-only extraction.")
            return False, None, True, reason

    prompt_text = original_text
    if len(prompt_text) > MAX_LLM_INPUT_CHARS:
        prompt_text = prompt_text[:MAX_LLM_INPUT_CHARS]
        warnings.append(
            f"input_truncated_for_llm: truncated from {len(original_text)} to {MAX_LLM_INPUT_CHARS} chars "
            "(regex ran on full text)."
        )

    existing_summary = [
        {"type": ind.type.value, "value": ind.value}
        for ind in collector.items[:40]
    ]
    few_shot_block = _format_few_shot(few_shot_examples)
    system_prompt = _load_prompt_template()
    user_parts = []
    if few_shot_block:
        user_parts.append(few_shot_block)
    user_parts.append(
        "Already extracted by deterministic regex (do NOT override; return only genuinely missed indicators):\n"
        + json.dumps(existing_summary, ensure_ascii=False)
    )
    user_parts.append("Complaint text:\n" + prompt_text)
    user_prompt = "\n\n".join(user_parts)

    try:
        resp = client.generate_json(
            user_prompt,
            _LLM_SCHEMA,
            system_prompt=system_prompt,
            schema_name="indicator_extraction",
            temperature=0.0,
        )
    except Exception as exc:
        reason = f"llm_call_failed:{type(exc).__name__}:{exc}"
        warnings.append(f"LLM call raised ({reason}); continuing with regex-only indicators.")
        return False, None, True, reason

    backend = getattr(resp, "backend", None) or "unknown"
    model = getattr(resp, "model", None) or ""
    llm_model = f"{backend}:{model}" if model else (backend if backend != "none" else None)

    if not getattr(resp, "ok", False):
        reason = getattr(resp, "degradation_reason", None) or getattr(resp, "error", None) or "llm_unavailable"
        warnings.append(f"LLM degraded ({reason}); returning regex-only extraction.")
        return False, llm_model, True, reason

    data = getattr(resp, "data", None)
    if not isinstance(data, dict) or not isinstance(data.get("indicators"), list):
        reason = "llm_malformed_schema"
        rejected.append({"candidate": data, "reason": reason})
        warnings.append("LLM response did not contain a valid 'indicators' list; kept regex-only output.")
        return False, llm_model, True, reason

    for raw_cand in data["indicators"]:
        if not isinstance(raw_cand, dict):
            rejected.append({"candidate": raw_cand, "reason": "candidate_not_object"})
            continue
        type_str = raw_cand.get("type")
        val_raw = raw_cand.get("value")
        span_raw = raw_cand.get("source_span", "")
        conf_raw = raw_cand.get("confidence", 0.6)
        cand_reason = str(raw_cand.get("reason") or "LLM candidate validated by regex")

        if not isinstance(type_str, str) or type_str not in {t.value for t in IndicatorType}:
            rejected.append({"candidate": raw_cand, "reason": f"invalid_type:{type_str}"})
            continue
        if not isinstance(val_raw, str) or not val_raw.strip():
            rejected.append({"candidate": raw_cand, "reason": "missing_or_empty_value"})
            continue
        if not isinstance(span_raw, str):
            span_raw = ""
        try:
            conf_val = float(conf_raw)
        except (TypeError, ValueError):
            rejected.append({"candidate": raw_cand, "reason": "invalid_confidence"})
            continue
        if not (0.0 <= conf_val <= 1.0):
            rejected.append({"candidate": raw_cand, "reason": "confidence_out_of_range"})
            continue

        ind_type = IndicatorType(type_str)
        is_valid, norm_val, invalid_reason = _validate_and_normalise_candidate(ind_type, val_raw)
        if not is_valid:
            rejected.append({"candidate": raw_cand, "reason": f"failed_validation:{invalid_reason}"})
            continue

        conflict = collector.conflicts_with_authoritative(ind_type, norm_val)
        if conflict:
            rejected.append({"candidate": raw_cand, "reason": conflict})
            continue

        if not _is_grounded_in_text(span_raw, ind_type, norm_val, original_text, normalised_text):
            rejected.append({"candidate": raw_cand, "reason": "ungrounded_in_source_text"})
            continue

        orig_start: Optional[int] = None
        orig_end: Optional[int] = None
        loc_target = span_raw.strip() or val_raw.strip()
        pos = original_text.lower().find(loc_target.lower())
        if pos != -1:
            orig_start = pos
            orig_end = pos + len(loc_target)

        # Cap LLM-only additions below authoritative regex certainty.
        capped_conf = round(min(max(conf_val, 0.05), 0.85), 3)
        reasons = [cand_reason, "revalidated_by_type_regex", "added_by_llm_non_overriding"]
        if via_ocr:
            reasons.append("extracted_from_ocr_text")
        collector.add(
            Indicator(
                type=ind_type,
                value=norm_val,
                confidence=capped_conf,
                source="llm",
                raw_value=val_raw.strip(),
                source_span=span_raw.strip() or val_raw.strip(),
                span_start=orig_start,
                span_end=orig_end,
                method=ExtractionMethod.LLM,
                field_name=field_name,
                reasons=reasons,
                is_recommendation=True,
                metadata={"via_ocr": True} if via_ocr else {},
            ),
            authoritative=False,
        )

    degraded = bool(getattr(resp, "degraded", False))
    degradation_reason = getattr(resp, "degradation_reason", None)
    return True, llm_model, degraded, degradation_reason


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def extract_indicators_detailed(
    text: str,
    *,
    use_llm: bool = True,
    few_shot_examples: Optional[Sequence[Any]] = None,
    field_name: str = "narrative",
    llm_client: Any = None,
    via_ocr: bool = False,
) -> ExtractionResult:
    """Run full M1 hybrid extraction on a single text block and return ``ExtractionResult``."""
    safe_text = text if isinstance(text, str) else ("" if text is None else str(text))
    if not safe_text.strip():
        return ExtractionResult(
            indicators=[],
            normalised_text="",
            llm_used=False,
            degraded=False,
            warnings=[],
            is_recommendation=True,
        )

    # Stage 1: refang / normalise (preserving origin spans).
    refanged = refang_text_with_spans(safe_text)
    collector = _IndicatorCollector()

    # Stage 2: deterministic regex extractors on refanged text.
    occupied = _run_regex_pass_refanged(
        safe_text,
        refanged,
        collector,
        field_name=field_name,
        via_ocr=via_ocr,
    )

    # Stage 3: Tamil-digit normalisation -> numeric/phone/payment regex pass.
    tamil_normalised = _normalise_tamil_with_spans(refanged)
    _run_regex_pass_tamil_normalised(
        safe_text,
        tamil_normalised,
        occupied,
        collector,
        field_name=field_name,
        via_ocr=via_ocr,
    )

    warnings: List[str] = []
    rejected: List[Dict[str, Any]] = []
    llm_used = False
    llm_model: Optional[str] = None
    degraded = False
    degradation_reason: Optional[str] = None

    # Stage 4-6: optional LLM pass + strict re-validation + non-overriding merge.
    if use_llm:
        llm_used, llm_model, degraded, degradation_reason = _run_llm_pass(
            safe_text,
            tamil_normalised.text,
            collector,
            few_shot_examples=few_shot_examples,
            field_name=field_name,
            via_ocr=via_ocr,
            llm_client=llm_client,
            warnings=warnings,
            rejected=rejected,
        )

    return ExtractionResult(
        indicators=collector.items,
        normalised_text=tamil_normalised.text,
        llm_used=llm_used,
        llm_model=llm_model,
        degraded=degraded,
        degradation_reason=degradation_reason,
        rejected_llm_candidates=rejected,
        ocr_used=via_ocr,
        warnings=warnings,
        is_recommendation=True,
    )


def extract_indicators(text: str) -> List[Indicator]:
    """Backward-compatible deterministic indicator extractor returning ``List[Indicator]``.

    Runs the offline refang -> regex -> Tamil-digit normalisation pipeline
    (``use_llm=False``) so existing callers (``graph.py``, ``test_smoke.py``)
    stay fast and network/Ollama-independent. Use
    :func:`extract_indicators_detailed` for the full hybrid LLM pipeline.
    """
    return extract_indicators_detailed(text, use_llm=False).indicators


def _extract_structured_field(
    field_key: str,
    raw_field: Any,
    ind_type: IndicatorType,
    collector: _IndicatorCollector,
    warnings: List[str],
) -> None:
    if raw_field is None:
        return
    raw_str = str(raw_field).strip()
    if not raw_str:
        return

    refanged = refang_text_with_spans(raw_str)
    tamil_norm = _normalise_tamil_with_spans(refanged)
    val = tamil_norm.text.strip()
    # Handle URL fields that actually hold t.me / wa.me links.
    effective_type = ind_type
    if ind_type == IndicatorType.URL:
        if re.fullmatch(r"(?i)(?:https?://)?(?:www\.)?(?:t\.me|telegram\.me)/[A-Za-z0-9_+/]{3,80}", val):
            effective_type = IndicatorType.TELEGRAM
        elif re.fullmatch(r"(?i)(?:https?://)?(?:www\.)?(?:wa\.me/\+?\d{7,15}|chat\.whatsapp\.com/[A-Za-z0-9]{10,40})", val):
            effective_type = IndicatorType.WHATSAPP

    raw_tokens: List[Tuple[str, int, int]]
    if effective_type in (IndicatorType.URL, IndicatorType.TELEGRAM, IndicatorType.WHATSAPP):
        raw_tokens = [(raw_str, 0, len(raw_str))]
    else:
        raw_tokens = []
        for seg in re.finditer(r"[^,;\n]+", raw_str):
            seg_txt = seg.group(0)
            stripped = seg_txt.strip()
            if not stripped:
                continue
            lead = len(seg_txt) - len(seg_txt.lstrip())
            start = seg.start() + lead
            raw_tokens.append((stripped, start, start + len(stripped)))

    matched_any = False
    for raw_tok, tok_start, tok_end in raw_tokens:
        tok = normalise_tamil_digits(refang_text(raw_tok)).strip()
        if not tok:
            continue
        ok, norm_val, reason = _validate_and_normalise_candidate(effective_type, tok)
        if not ok:
            warnings.append(f"structured_field_rejected:{field_key}:{reason}")
            continue
        matched_any = True
        used_tamil = bool(_TAMIL_DIGIT_RE.search(raw_tok))
        reasons = [f"extracted from structured field '{field_key}'"]
        if used_tamil:
            reasons.append("tamil_digits_normalised")
        if raw_tok.lower() != norm_val.lower() and not used_tamil and effective_type in (
            IndicatorType.URL, IndicatorType.DOMAIN, IndicatorType.EMAIL,
        ):
            reasons.append("defanged_normalised")
        meta: Dict[str, Any] = {"tamil_digits": True} if used_tamil else {}
        collector.add(
            Indicator(
                type=effective_type,
                value=norm_val,
                confidence=0.98 if not used_tamil else 0.96,
                source="structured_field",
                raw_value=raw_tok,
                source_span=f"{field_key}: {raw_tok}",
                span_start=tok_start,
                span_end=tok_end,
                method=ExtractionMethod.STRUCTURED_FIELD,
                field_name=field_key,
                reasons=reasons,
                is_recommendation=True,
                metadata=meta,
            ),
            authoritative=True,
        )
        if effective_type == IndicatorType.URL:
            host = _extract_domain_from_url(norm_val)
            if host and host not in _MESSAGING_DOMAINS:
                collector.add(
                    Indicator(
                        type=IndicatorType.DOMAIN,
                        value=host,
                        confidence=0.97,
                        source="structured_field",
                        raw_value=raw_tok,
                        source_span=f"{field_key}: {raw_tok}",
                        span_start=tok_start,
                        span_end=tok_end,
                        method=ExtractionMethod.STRUCTURED_FIELD,
                        field_name=field_key,
                        reasons=[f"derived hostname from structured field '{field_key}'"],
                        is_recommendation=True,
                    ),
                    authoritative=True,
                )

    if not matched_any and raw_str:
        # Fallback: run regex over the structured cell in case it contains mixed prose.
        temp = extract_indicators_detailed(raw_str, use_llm=False, field_name=field_key)
        for ind in temp.indicators:
            collector.add(ind, authoritative=True)


def extract_from_row(
    row: Dict[str, Any],
    *,
    use_llm: bool = True,
    few_shot_examples: Optional[Sequence[Any]] = None,
    llm_client: Any = None,
) -> ExtractionResult:
    """Extract and merge indicators from a CSV/XLSX suspect-detail row dict."""
    if not isinstance(row, dict) or not row:
        return ExtractionResult(is_recommendation=True)

    collector = _IndicatorCollector()
    warnings: List[str] = []

    # 1. Structured suspect fields first (authoritative).
    lowered_row = {str(k).strip().lower(): (k, v) for k, v in row.items() if k is not None}
    for key_low, ind_type in _STRUCTURED_FIELD_MAP.items():
        if key_low in lowered_row:
            orig_key, val = lowered_row[key_low]
            _extract_structured_field(str(orig_key), val, ind_type, collector, warnings)

    # 2. Narrative free-text field (hybrid pipeline).
    narrative_text = ""
    narrative_field = "narrative"
    for candidate in _NARRATIVE_FIELDS:
        if candidate in lowered_row and lowered_row[candidate][1] not in (None, ""):
            narrative_field = str(lowered_row[candidate][0])
            narrative_text = str(lowered_row[candidate][1])
            break

    if not narrative_text.strip():
        return ExtractionResult(
            indicators=collector.items,
            normalised_text="",
            llm_used=False,
            degraded=False,
            warnings=warnings,
            is_recommendation=True,
        )

    # Stage 1-3 on narrative.
    refanged = refang_text_with_spans(narrative_text)
    occupied = _run_regex_pass_refanged(
        narrative_text,
        refanged,
        collector,
        field_name=narrative_field,
        via_ocr=False,
    )
    tamil_normalised = _normalise_tamil_with_spans(refanged)
    _run_regex_pass_tamil_normalised(
        narrative_text,
        tamil_normalised,
        occupied,
        collector,
        field_name=narrative_field,
        via_ocr=False,
    )

    rejected: List[Dict[str, Any]] = []
    llm_used = False
    llm_model: Optional[str] = None
    degraded = False
    degradation_reason: Optional[str] = None

    # Stage 4-6 on narrative (structured + regex remain authoritative).
    if use_llm:
        llm_used, llm_model, degraded, degradation_reason = _run_llm_pass(
            narrative_text,
            tamil_normalised.text,
            collector,
            few_shot_examples=few_shot_examples,
            field_name=narrative_field,
            via_ocr=False,
            llm_client=llm_client,
            warnings=warnings,
            rejected=rejected,
        )

    return ExtractionResult(
        indicators=collector.items,
        normalised_text=tamil_normalised.text,
        llm_used=llm_used,
        llm_model=llm_model,
        degraded=degraded,
        degradation_reason=degradation_reason,
        rejected_llm_candidates=rejected,
        ocr_used=False,
        warnings=warnings,
        is_recommendation=True,
    )


def extract_from_file(
    path: Union[str, Path],
    *,
    use_llm: bool = True,
    few_shot_examples: Optional[Sequence[Any]] = None,
    llm_client: Any = None,
    ocr_langs: str = "eng+tam",
) -> List[ExtractionResult]:
    """Extract indicators from a CSV, XLSX, image (via OCR), or PDF file."""
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError(f"Input file not found: {file_path}")

    suffix = file_path.suffix.lower()

    if suffix == ".csv":
        results: List[ExtractionResult] = []
        with file_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if any((str(v).strip() if v is not None else "") for v in row.values()):
                    results.append(
                        extract_from_row(
                            row,
                            use_llm=use_llm,
                            few_shot_examples=few_shot_examples,
                            llm_client=llm_client,
                        )
                    )
        return results

    if suffix in (".xlsx", ".xlsm"):
        import openpyxl

        results = []
        wb = openpyxl.load_workbook(str(file_path), read_only=True, data_only=True)
        try:
            ws = wb.active
            rows_iter = ws.iter_rows(values_only=True)
            headers = next(rows_iter, None)
            if not headers:
                return []
            header_names = [str(h).strip() if h is not None else f"col_{i}" for i, h in enumerate(headers)]
            for vals in rows_iter:
                if vals is None or not any(v is not None and str(v).strip() for v in vals):
                    continue
                row_dict = {
                    header_names[i]: (vals[i] if i < len(vals) else "")
                    for i in range(len(header_names))
                }
                results.append(
                    extract_from_row(
                        row_dict,
                        use_llm=use_llm,
                        few_shot_examples=few_shot_examples,
                        llm_client=llm_client,
                    )
                )
        finally:
            wb.close()
        return results

    if suffix in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"):
        from backend.ai.ocr import extract_text_from_image

        ocr_res = extract_text_from_image(file_path, langs=ocr_langs)
        if not ocr_res.ok:
            return [
                ExtractionResult(
                    indicators=[],
                    normalised_text="",
                    ocr_used=True,
                    ocr_engine=ocr_res.engine,
                    degraded=True,
                    degradation_reason=ocr_res.degradation_reason or "ocr_failed",
                    warnings=list(ocr_res.warnings),
                    is_recommendation=True,
                )
            ]
        res = extract_indicators_detailed(
            ocr_res.text,
            use_llm=use_llm,
            few_shot_examples=few_shot_examples,
            field_name="ocr_text",
            llm_client=llm_client,
            via_ocr=True,
        )
        res.ocr_used = True
        res.ocr_engine = ocr_res.engine
        res.warnings = list(ocr_res.warnings) + res.warnings
        if ocr_res.degraded:
            res.degraded = True
            res.degradation_reason = res.degradation_reason or ocr_res.degradation_reason
        return [res]

    if suffix == ".pdf":
        from backend.ai.ocr import extract_text_from_pdf

        pdf_res = extract_text_from_pdf(file_path, langs=ocr_langs)
        if not pdf_res.ok:
            return [
                ExtractionResult(
                    indicators=[],
                    normalised_text="",
                    ocr_used=pdf_res.engine != "pypdf",
                    ocr_engine=pdf_res.engine,
                    degraded=True,
                    degradation_reason=pdf_res.degradation_reason or "pdf_failed",
                    warnings=list(pdf_res.warnings),
                    is_recommendation=True,
                )
            ]
        used_ocr = "tesseract" in (pdf_res.engine or "")
        res = extract_indicators_detailed(
            pdf_res.text,
            use_llm=use_llm,
            few_shot_examples=few_shot_examples,
            field_name="pdf_text",
            llm_client=llm_client,
            via_ocr=used_ocr,
        )
        res.ocr_used = used_ocr
        res.ocr_engine = pdf_res.engine
        res.warnings = list(pdf_res.warnings) + res.warnings
        if pdf_res.degraded:
            res.degraded = True
            res.degradation_reason = res.degradation_reason or pdf_res.degradation_reason
        return [res]

    raise ValueError(f"Unsupported file extension for indicator extraction: {suffix}")
