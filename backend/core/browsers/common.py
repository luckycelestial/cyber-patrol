"""Shared helpers for Obscura + Rustwright browser stack."""

from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlparse

ROOT_DIR = Path(__file__).resolve().parents[3]
DEFAULT_SNAPSHOT_DIR = ROOT_DIR / "data" / "seed" / "cached_snapshots"

PROFILES: Dict[str, Dict[str, Any]] = {
    "desktop": {
        "viewport": {"width": 1366, "height": 768},
        "user_agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "is_mobile": False,
    },
    "mobile": {
        "viewport": {"width": 390, "height": 844},
        "user_agent": (
            "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
        ),
        "is_mobile": True,
    },
}

ERROR_CODES = {
    "DNS_FAILURE",
    "TIMEOUT",
    "ACCESS_DENIED",
    "CAPTCHA_PROTECTED",
    "LOGIN_REQUIRED",
    "ACCOUNT_SUSPENDED",
    "GEO_BLOCKED",
    "DOMAIN_EXPIRED",
    "SSRF_BLOCKED",
    "BLOCKED_SCHEME",
    "INVALID_URL",
}


def is_offline_replay() -> bool:
    return os.getenv("OFFLINE_REPLAY_MODE", "false").strip().lower() in {"1", "true", "yes", "on"}


def get_browser_timeout() -> float:
    raw = os.getenv("BROWSER_TIMEOUT_SEC", "15")
    try:
        val = float(raw)
        return max(5.0, min(val, 30.0))
    except ValueError:
        return 15.0


def get_evidence_dir() -> Path:
    return Path(os.getenv("EVIDENCE_DIR", str(ROOT_DIR / "data" / "evidence")))


def is_public_ip(ip_str: str) -> bool:
    """Return True only if ip_str is a globally routable unicast IP address."""
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    if addr.version == 6 and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return addr.is_global and not (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def validate_public_http_url(url: str, resolve_dns: bool = True) -> tuple[bool, Optional[str]]:
    """
    Validate that a URL uses http/https and does not target localhost or private/reserved networks.

    Returns (is_allowed, error_code). Does not replace OS/container network-layer egress controls.
    """
    raw = (url or "").strip()
    if not raw:
        return False, "INVALID_URL"

    lower_raw = raw.lower()
    # Reject explicit non-HTTP(S) schemes before normalize_url() can prepend https://.
    if lower_raw.startswith(("javascript:", "data:", "file:", "blob:", "about:", "chrome:", "chrome-extension:", "view-source:", "ftp:", "gopher:", "ws:", "wss:")):
        return False, "BLOCKED_SCHEME"
    scheme_match = re.match(r"^([a-zA-Z][a-zA-Z0-9+.\-]*)://", raw)
    if scheme_match and scheme_match.group(1).lower() not in {"http", "https", "hxxp", "hxxps"}:
        return False, "BLOCKED_SCHEME"

    norm = normalize_url(raw)
    parsed = urlparse(norm)
    if parsed.scheme.lower() not in {"http", "https"}:
        return False, "BLOCKED_SCHEME"
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        return False, "INVALID_URL"
    if host == "localhost" or host.endswith(".localhost") or host.endswith(".local") or host in {"metadata.google.internal", "metadata.goog"}:
        return False, "SSRF_BLOCKED"

    try:
        ipaddress.ip_address(host)
        if not is_public_ip(host):
            return False, "SSRF_BLOCKED"
        return True, None
    except ValueError:
        pass

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
        except OSError:
            return False, "DNS_FAILURE"
        for info in infos:
            ip_str = info[4][0]
            if not is_public_ip(ip_str):
                return False, "SSRF_BLOCKED"
    return True, None


def sanitize_filename_stem(value: str, fallback: str = "item") -> str:
    """Sanitize an identifier so it cannot traverse directories when used in a filename."""
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", (value or "").strip()).strip("._")
    if not cleaned or ".." in cleaned:
        return fallback
    return cleaned[:120]


def normalize_url(url: str) -> str:
    """Refang obfuscated URLs like hxxps://example[.]com/path -> https://example.com/path."""
    cleaned = url.strip()
    cleaned = re.sub(r"^hxxps://", "https://", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"^hxxp://", "http://", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.replace("[.]", ".").replace("(.)", ".")
    if not re.match(r"^(https?|data|file)://", cleaned, flags=re.IGNORECASE) and not cleaned.lower().startswith("data:"):
        cleaned = f"https://{cleaned}"
    return cleaned


def url_to_slug(url: str) -> str:
    parsed = urlparse(normalize_url(url))
    host = parsed.netloc or "unknown"
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "_", host).strip("_")
    return slug or "unknown"


def get_profile_config(profile: str = "desktop") -> Dict[str, Any]:
    key = (profile or "desktop").strip().lower()
    if key not in PROFILES:
        key = "desktop"
    return PROFILES[key]


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip = False
        self._in_title = False
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t in {"script", "style", "noscript"}:
            self._skip = True
        elif t == "title":
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in {"script", "style", "noscript"}:
            self._skip = False
        elif t == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        stripped = data.strip()
        if not stripped:
            return
        if self._in_title:
            self.title_parts.append(stripped)
        self.text_parts.append(stripped)


def extract_title_and_text(html: str) -> tuple[str, str]:
    parser = _TextExtractor()
    try:
        parser.feed(html or "")
    except Exception:
        return "", ""
    title = " ".join(parser.title_parts).strip()
    text = " ".join(parser.text_parts).strip()
    return title, text


def classify_failure(status_code: Optional[int], html: str = "", exc: Optional[Exception] = None) -> Optional[str]:
    """Map HTTP status, page content, or network exceptions to structured error codes."""
    if exc is not None:
        msg = f"{type(exc).__name__}: {exc}".lower()
        if "timeout" in msg or "timed out" in msg:
            return "TIMEOUT"
        if any(k in msg for k in ("name or service not known", "nodename", "getaddrinfo", "dns", "nxdomain", "err_name_not_resolved")):
            return "DNS_FAILURE"
        if any(k in msg for k in ("connection refused", "err_connection_refused", "connecterror")):
            return "DNS_FAILURE"
        return "TIMEOUT"

    lower_html = (html or "").lower()
    if any(k in lower_html for k in ("cf-turnstile", "g-recaptcha", "hcaptcha", "verify you are human", "captcha")):
        return "CAPTCHA_PROTECTED"
    if any(k in lower_html for k in ("account suspended", "this account has been suspended", "suspended domain")):
        return "ACCOUNT_SUSPENDED"
    if any(k in lower_html for k in ("domain has expired", "domain expired", "renew this domain", "parked free")):
        return "DOMAIN_EXPIRED"
    if any(k in lower_html for k in ("not available in your country", "geo-blocked", "geoblocked", "access from your region")):
        return "GEO_BLOCKED"

    if status_code in (401, 407):
        return "LOGIN_REQUIRED"
    if status_code == 403:
        return "ACCESS_DENIED"
    if status_code == 451:
        return "GEO_BLOCKED"
    if status_code in (408, 504):
        return "TIMEOUT"
    if status_code and status_code >= 500:
        return "ACCESS_DENIED"
    return None


def load_cached_snapshot(
    url: str,
    profile: str = "desktop",
    snapshot_dir: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Load pre-cached offline snapshot for a URL/domain + profile if available."""
    base_dir = snapshot_dir or Path(os.getenv("OFFLINE_SNAPSHOT_DIR", str(DEFAULT_SNAPSHOT_DIR)))
    if not base_dir.exists():
        return None

    norm = normalize_url(url)
    slug = url_to_slug(norm)
    prof = (profile or "desktop").strip().lower()

    candidates = [
        base_dir / f"{slug}_{prof}.json",
        base_dir / f"{slug}.json",
    ]
    for meta_path in candidates:
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            html_file = meta.get("html_file")
            screenshot_file = meta.get("screenshot_file")
            html = ""
            if html_file and (base_dir / html_file).exists():
                html = (base_dir / html_file).read_text(encoding="utf-8")
            screenshot_path = str(base_dir / screenshot_file) if screenshot_file and (base_dir / screenshot_file).exists() else ""
            meta["html"] = html
            meta["dom_html"] = html
            meta["screenshot_path"] = screenshot_path
            meta["offline_replay"] = True
            meta.setdefault("profile", prof)
            meta.setdefault("url", norm)
            meta.setdefault("final_url", norm)
            return meta
    return None
