"""Safe domain, DNS, WHOIS/RDAP, IP/ASN, and SSL certificate intelligence enrichment."""

from __future__ import annotations

import ipaddress
import os
import re
import socket
import ssl
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import httpx

from backend.core.browsers.common import (
    is_offline_replay,
    is_public_ip,
    normalize_url,
    validate_public_http_url,
)

_DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_ASN_RE = re.compile(r"\b(AS\d+)\b", re.IGNORECASE)
_CLOUD_METADATA_HOSTS = {
    "metadata.google.internal",
    "metadata.goog",
    "169.254.169.254",
    "169.254.170.2",
    "fd00:ec2::254",
}


def get_domain_intel_timeout() -> float:
    raw = os.getenv("DOMAIN_INTEL_TIMEOUT_SEC", "5")
    try:
        return max(1.0, min(float(raw), 15.0))
    except ValueError:
        return 5.0


def extract_and_validate_domain(raw_input: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Normalize a domain or URL input and validate it is a safe, syntactically valid public hostname.

    Returns (normalized_domain, error_code).
    """
    if not raw_input or not raw_input.strip():
        return None, "INVALID_DOMAIN"

    candidate = raw_input.strip()
    if "://" in candidate or candidate.lower().startswith(("hxxp://", "hxxps://")):
        norm = normalize_url(candidate)
        parsed = urlparse(norm)
        if parsed.scheme.lower() not in {"http", "https"}:
            return None, "BLOCKED_SCHEME"
        host = parsed.hostname or ""
    elif candidate.lower().startswith(("file:", "javascript:", "data:")):
        return None, "BLOCKED_SCHEME"
    else:
        parsed = urlparse(f"https://{candidate}")
        host = parsed.hostname or ""

    host = host.strip().lower().rstrip(".")
    if not host or len(host) > 253:
        return None, "INVALID_DOMAIN"

    if host in _CLOUD_METADATA_HOSTS or host == "localhost" or host.endswith((".localhost", ".local")):
        return None, "SSRF_BLOCKED"

    # Reject raw IP literals that are non-public (and flag public literals safely)
    try:
        addr = ipaddress.ip_address(host)
        if not is_public_ip(str(addr)):
            return None, "SSRF_BLOCKED"
        return str(addr), None
    except ValueError:
        pass

    if ".." in host or "." not in host:
        return None, "INVALID_DOMAIN"

    labels = host.split(".")
    if not all(_DOMAIN_LABEL_RE.match(label) for label in labels):
        return None, "INVALID_DOMAIN"

    return host, None


def _resolve_public_dns_ips(domain: str, timeout: float) -> Tuple[List[str], List[str], Optional[str]]:
    """
    Resolve A (IPv4) and AAAA (IPv6) addresses via system resolver and reject non-public results.

    Returns (ipv4_list, ipv6_list, error_code).
    """
    # If input is already a validated public IP literal, return directly.
    try:
        addr = ipaddress.ip_address(domain)
        if not is_public_ip(str(addr)):
            return [], [], "SSRF_BLOCKED"
        return ([str(addr)], [], None) if addr.version == 4 else ([], [str(addr)], None)
    except ValueError:
        pass

    executor = ThreadPoolExecutor(max_workers=1)
    try:
        future = executor.submit(socket.getaddrinfo, domain, None, type=socket.SOCK_STREAM)
        infos = future.result(timeout=timeout)
    except FuturesTimeoutError:
        return [], [], "TIMEOUT"
    except OSError:
        return [], [], "DNS_FAILURE"
    finally:
        executor.shutdown(wait=False, cancel_futures=True)

    ipv4: List[str] = []
    ipv6: List[str] = []
    for info in infos:
        ip_str = str(info[4][0])
        if not is_public_ip(ip_str):
            return [], [], "SSRF_BLOCKED"
        try:
            parsed_ip = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if parsed_ip.version == 4 and ip_str not in ipv4:
            ipv4.append(ip_str)
        elif parsed_ip.version == 6 and ip_str not in ipv6:
            ipv6.append(ip_str)

    if not ipv4 and not ipv6:
        return [], [], "DNS_FAILURE"
    return sorted(ipv4), sorted(ipv6), None


def _fetch_dns_doh_records(domain: str, record_type: str, timeout: float) -> Tuple[List[str], str]:
    """Query documented DNS-over-HTTPS JSON API (default: https://dns.google/resolve) for MX/NS records."""
    base_url = os.getenv("DNS_DOH_URL", "https://dns.google/resolve")
    try:
        with httpx.Client(timeout=httpx.Timeout(timeout)) as client:
            resp = client.get(base_url, params={"name": domain, "type": record_type})
            resp.raise_for_status()
            data = resp.json()
    except httpx.TimeoutException:
        return [], f"TIMEOUT ({record_type})"
    except Exception as exc:
        return [], f"ERROR ({record_type}: {type(exc).__name__})"

    records: List[str] = []
    for answer in data.get("Answer", []) or []:
        val = str(answer.get("data", "")).strip()
        if val and val not in records:
            records.append(val)
    return records, ""


def _parse_iso_datetime(value: str) -> Optional[datetime]:
    if not value:
        return None
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _fetch_rdap_whois(domain: str, timeout: float) -> Tuple[Dict[str, Any], Optional[str]]:
    """Fetch registration date and domain age via documented RDAP protocol (https://rdap.org)."""
    base_url = os.getenv("RDAP_BASE_URL", "https://rdap.org/domain").rstrip("/")
    target_url = f"{base_url}/{domain}"
    allowed, block_code = validate_public_http_url(target_url, resolve_dns=True)
    if not allowed:
        return {}, block_code or "SSRF_BLOCKED"

    max_redirects = 5
    try:
        with httpx.Client(timeout=httpx.Timeout(timeout), follow_redirects=False) as client:
            current_url = target_url
            resp = None
            for _ in range(max_redirects + 1):
                resp = client.get(current_url)
                if resp.status_code in {301, 302, 303, 307, 308} and resp.headers.get("location"):
                    next_url = urljoin(current_url, resp.headers["location"])
                    hop_allowed, hop_code = validate_public_http_url(next_url, resolve_dns=True)
                    if not hop_allowed:
                        return {}, f"WHOIS_REDIRECT_BLOCKED:{hop_code or 'SSRF_BLOCKED'}"
                    current_url = next_url
                    continue
                break
            if resp is None or resp.status_code in {301, 302, 303, 307, 308}:
                return {}, "WHOIS_TOO_MANY_REDIRECTS"
            if resp.status_code == 404:
                return {}, "WHOIS_NOT_FOUND"
            resp.raise_for_status()
            data = resp.json()
    except httpx.TimeoutException:
        return {}, "WHOIS_TIMEOUT"
    except Exception as exc:
        return {}, f"WHOIS_ERROR:{type(exc).__name__}"

    registered_at: Optional[str] = None
    expires_at: Optional[str] = None
    for event in data.get("events", []) or []:
        action = str(event.get("eventAction", "")).lower()
        event_date = str(event.get("eventDate", "")).strip()
        if action == "registration" and not registered_at:
            registered_at = event_date
        elif action == "expiration" and not expires_at:
            expires_at = event_date

    age_days: Optional[int] = None
    reg_dt = _parse_iso_datetime(registered_at or "")
    if reg_dt is not None:
        age_days = max(0, (datetime.now(timezone.utc) - reg_dt).days)

    registrar: Optional[str] = None
    for entity in data.get("entities", []) or []:
        roles = [str(r).lower() for r in entity.get("roles", []) or []]
        if "registrar" in roles:
            vcard = entity.get("vcardArray") or []
            if len(vcard) == 2 and isinstance(vcard[1], list):
                for entry in vcard[1]:
                    if isinstance(entry, list) and len(entry) >= 4 and entry[0] == "fn":
                        registrar = str(entry[3])
                        break
            if registrar:
                break

    return {
        "registered_at": registered_at,
        "expires_at": expires_at,
        "whois_age_days": age_days,
        "registrar": registrar,
        "status": data.get("status", []),
        "provider": base_url,
    }, None


def _fetch_ip_asn_intel(ip_addr: str, timeout: float) -> Tuple[Dict[str, Any], Optional[str]]:
    """
    Fetch IP/ASN metadata using documented ipinfo.io JSON API.

    Revalidates the IP is globally routable before making any outbound call.
    """
    if not is_public_ip(ip_addr):
        return {}, "SSRF_BLOCKED"

    base_url = os.getenv("IP_INTEL_URL", "https://ipinfo.io").rstrip("/")
    token = os.getenv("IPINFO_TOKEN", "").strip()
    params = {"token": token} if token else None
    try:
        with httpx.Client(timeout=httpx.Timeout(timeout)) as client:
            resp = client.get(f"{base_url}/{ip_addr}/json", params=params)
            resp.raise_for_status()
            data = resp.json()
    except httpx.TimeoutException:
        return {}, "IP_INTEL_TIMEOUT"
    except Exception as exc:
        return {}, f"IP_INTEL_ERROR:{type(exc).__name__}"

    org = str(data.get("org", "") or "")
    asn_match = _ASN_RE.search(org)
    return {
        "ip": ip_addr,
        "asn": asn_match.group(1).upper() if asn_match else None,
        "org": org or None,
        "country": data.get("country"),
        "region": data.get("region"),
        "provider": base_url,
    }, None


def _inspect_ssl_certificate(domain: str, target_ip: str, timeout: float) -> Tuple[Dict[str, Any], Optional[str]]:
    """
    Inspect TLS certificate by connecting directly to a pre-validated public IP (anti-DNS-rebinding)
    while setting SNI/hostname verification to `domain`.
    """
    if not is_public_ip(target_ip):
        return {}, "SSRF_BLOCKED"

    try:
        addr = ipaddress.ip_address(target_ip)
        family = socket.AF_INET6 if addr.version == 6 else socket.AF_INET
    except ValueError:
        return {}, "INVALID_IP"

    context = ssl.create_default_context()
    hostname_verified = False
    try:
        raw_sock = socket.socket(family, socket.SOCK_STREAM)
        raw_sock.settimeout(timeout)
        try:
            raw_sock.connect((target_ip, 443))
            with context.wrap_socket(raw_sock, server_hostname=domain) as tls_sock:
                cert = tls_sock.getpeercert() or {}
                hostname_verified = True
        finally:
            try:
                raw_sock.close()
            except OSError:
                pass
    except ssl.SSLCertVerificationError as exc:
        return {
            "issuer": None,
            "subject": None,
            "not_before": None,
            "not_after": None,
            "hostname_verified": False,
            "is_expired": None,
            "error_detail": str(exc),
        }, "SSL_VERIFICATION_FAILED"
    except socket.timeout:
        return {}, "SSL_TIMEOUT"
    except OSError as exc:
        return {}, f"SSL_ERROR:{type(exc).__name__}"

    issuer_dict = {k: v for rdn in cert.get("issuer", ()) for k, v in rdn}
    subject_dict = {k: v for rdn in cert.get("subject", ()) for k, v in rdn}
    issuer_name = issuer_dict.get("organizationName") or issuer_dict.get("commonName")
    subject_name = subject_dict.get("commonName")
    not_before = cert.get("notBefore")
    not_after = cert.get("notAfter")

    is_expired: Optional[bool] = None
    if not_after:
        try:
            expiry_ts = ssl.cert_time_to_seconds(not_after)
            is_expired = datetime.now(timezone.utc).timestamp() > expiry_ts
        except (ValueError, OverflowError):
            is_expired = None

    return {
        "issuer": issuer_name,
        "subject": subject_name,
        "not_before": not_before,
        "not_after": not_after,
        "hostname_verified": hostname_verified,
        "is_expired": is_expired,
    }, None


def enrich_domain(
    domain: str,
    timeout_sec: Optional[float] = None,
    allow_network: bool = True,
) -> Dict[str, Any]:
    """
    Collect WHOIS/RDAP, DNS (A, AAAA, MX, NS), IP/ASN, and SSL certificate intelligence.

    Preserves existing top-level keys (`domain`, `whois_age_days`, `dns_a`, `ssl_issuer`, `asn`)
    while adding structured provenance, timestamps, and partial-failure error reporting.
    """
    checked_at = datetime.now(timezone.utc).isoformat()
    timeout = timeout_sec if timeout_sec is not None else get_domain_intel_timeout()
    clean_domain, val_error = extract_and_validate_domain(domain)

    result: Dict[str, Any] = {
        "domain": clean_domain or (domain or "").strip(),
        "whois_age_days": None,
        "dns_a": [],
        "dns_aaaa": [],
        "dns_mx": [],
        "dns_ns": [],
        "resolved_ips": [],
        "ssl_issuer": None,
        "ssl": {},
        "asn": None,
        "ip_intel": {},
        "whois": {},
        "checked_at": checked_at,
        "status": "ok",
        "errors": [],
        "provenance": {},
    }

    if val_error:
        result["status"] = "blocked" if val_error in {"SSRF_BLOCKED", "BLOCKED_SCHEME"} else "invalid"
        result["errors"].append(val_error)
        result["provenance"]["validation"] = "local_policy"
        return result

    assert clean_domain is not None

    if not allow_network or is_offline_replay():
        result["status"] = "skipped_offline"
        result["provenance"]["mode"] = "offline_replay" if is_offline_replay() else "network_disabled"
        return result

    # 1. Resolve A/AAAA and revalidate all IPs are public before ANY outbound connection.
    dns_a, dns_aaaa, dns_err = _resolve_public_dns_ips(clean_domain, timeout)
    result["dns_a"] = dns_a
    result["dns_aaaa"] = dns_aaaa
    result["resolved_ips"] = dns_a + dns_aaaa
    result["provenance"]["dns_a_aaaa"] = "system_resolver"
    if dns_err:
        result["errors"].append(dns_err)
        if dns_err == "SSRF_BLOCKED":
            result["status"] = "blocked"
            return result

    # 2. DNS MX & NS records via documented DoH JSON API (best-effort partial failure handling).
    mx_records, mx_err = _fetch_dns_doh_records(clean_domain, "MX", timeout)
    ns_records, ns_err = _fetch_dns_doh_records(clean_domain, "NS", timeout)
    result["dns_mx"] = mx_records
    result["dns_ns"] = ns_records
    result["provenance"]["dns_mx_ns"] = os.getenv("DNS_DOH_URL", "https://dns.google/resolve")
    if mx_err:
        result["errors"].append(mx_err)
    if ns_err:
        result["errors"].append(ns_err)

    # 3. WHOIS / RDAP registration info & domain age (skip raw IP literals).
    is_ip_literal = False
    try:
        ipaddress.ip_address(clean_domain)
        is_ip_literal = True
    except ValueError:
        pass
    if not is_ip_literal:
        whois_info, whois_err = _fetch_rdap_whois(clean_domain, timeout)
        result["whois"] = whois_info
        result["whois_age_days"] = whois_info.get("whois_age_days")
        result["provenance"]["whois"] = os.getenv("RDAP_BASE_URL", "https://rdap.org/domain")
        if whois_err:
            result["errors"].append(whois_err)

    # 4. IP & ASN enrichment using first pre-validated public IP.
    target_ip = result["resolved_ips"][0] if result["resolved_ips"] else None
    if target_ip:
        ip_info, ip_err = _fetch_ip_asn_intel(target_ip, timeout)
        result["ip_intel"] = ip_info
        result["asn"] = ip_info.get("asn")
        result["provenance"]["ip_intel"] = os.getenv("IP_INTEL_URL", "https://ipinfo.io")
        if ip_err:
            result["errors"].append(ip_err)

        # 5. SSL inspection pinned directly to pre-validated target_ip (DNS-rebinding mitigation).
        ssl_info, ssl_err = _inspect_ssl_certificate(clean_domain, target_ip, timeout)
        result["ssl"] = ssl_info
        result["ssl_issuer"] = ssl_info.get("issuer")
        result["provenance"]["ssl"] = "direct_tls_pinned_ip"
        if ssl_err:
            result["errors"].append(ssl_err)

    if result["errors"]:
        has_any_data = bool(
            result["resolved_ips"]
            or result["dns_mx"]
            or result["dns_ns"]
            or result["whois"]
            or result["ssl"]
            or result["ip_intel"]
        )
        result["status"] = "partial" if has_any_data else "failed"

    return result
