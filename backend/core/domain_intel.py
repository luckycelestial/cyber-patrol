from typing import Any, Dict


def enrich_domain(domain: str) -> Dict[str, Any]:
    """WHOIS, DNS, SSL cert & ASN enrichment."""
    return {
        "domain": domain,
        "whois_age_days": None,
        "dns_a": [],
        "ssl_issuer": None,
        "asn": None,
    }
