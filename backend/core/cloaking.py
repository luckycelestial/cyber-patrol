from typing import Dict


def diff_user_agents(desktop_html: str, mobile_html: str) -> Dict[str, object]:
    """Desktop vs. Mobile User-Agent diffing for cloaking detection."""
    cloaking_detected = desktop_html.strip() != mobile_html.strip()
    return {
        "cloaking_detected": cloaking_detected,
        "desktop_len": len(desktop_html),
        "mobile_len": len(mobile_html),
    }
