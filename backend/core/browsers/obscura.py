"""Obscura: Fast, stealthy first-pass HTTP/headless fetcher with strict timeouts."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

import httpx

from backend.core.browsers.common import (
    classify_failure,
    extract_title_and_text,
    get_browser_timeout,
    get_profile_config,
    is_offline_replay,
    load_cached_snapshot,
    normalize_url,
    validate_public_http_url,
)


def _obscura_cli_fetch(url: str, timeout_sec: float, user_agent: str) -> Optional[Dict[str, Any]]:
    """Invoke native `obscura` CLI binary if installed on PATH."""
    binary = shutil.which("obscura")
    if not binary:
        return None
    try:
        proc = subprocess.run(
            [binary, "fetch", url, "--user-agent", user_agent, "--timeout", str(int(timeout_sec))],
            capture_output=True,
            text=True,
            timeout=timeout_sec + 2,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            try:
                data = json.loads(proc.stdout)
                if isinstance(data, dict) and "html" in data:
                    return data
            except json.JSONDecodeError:
                return {"html": proc.stdout, "status_code": 200, "final_url": url}
    except Exception:
        return None
    return None


async def fetch_first_pass(
    url: str,
    user_agent: str = "desktop",
    profile: Optional[str] = None,
    timeout_sec: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Fast, stealthy first-pass fetcher.

    Supports `profile="desktop"|"mobile"` (or `user_agent="desktop"|"mobile"` for
    backward compatibility), strict 10-15s timeout, redirect-chain tracing,
    lightweight text extraction, structured error codes, and Offline Replay Mode.
    """
    resolved_profile = (profile or ("mobile" if user_agent == "mobile" else "desktop")).lower()
    prof_cfg = get_profile_config(resolved_profile)
    ua_string = (
        prof_cfg["user_agent"]
        if user_agent in ("desktop", "mobile", "", None)
        else user_agent
    )
    norm_url = normalize_url(url)
    timeout = timeout_sec if timeout_sec is not None else get_browser_timeout()
    captured_at = datetime.now(timezone.utc).isoformat()

    if is_offline_replay():
        cached = load_cached_snapshot(norm_url, profile=resolved_profile)
        if cached is not None:
            html = cached.get("html", "")
            title, text = extract_title_and_text(html)
            return {
                "engine": "obscura",
                "url": norm_url,
                "final_url": cached.get("final_url", norm_url),
                "profile": resolved_profile,
                "user_agent": ua_string,
                "status_code": cached.get("status_code"),
                "title": cached.get("title") or title,
                "text": text[:4000],
                "html": html,
                "headers": cached.get("headers", {}),
                "redirect_chain": cached.get("redirect_chain", [norm_url]),
                "error_code": cached.get("error_code"),
                "captured_at": cached.get("captured_at", captured_at),
                "offline_replay": True,
            }

    # SSRF guardrail: reject non-http(s) schemes and private/loopback/link-local targets
    allowed, block_code = validate_public_http_url(norm_url, resolve_dns=True)
    if not allowed:
        return {
            "engine": "obscura",
            "url": norm_url,
            "final_url": norm_url,
            "profile": resolved_profile,
            "user_agent": ua_string,
            "status_code": None,
            "title": "",
            "text": "",
            "html": "",
            "headers": {},
            "redirect_chain": [norm_url],
            "error_code": block_code,
            "error_detail": f"URL rejected by safety policy ({block_code}).",
            "captured_at": captured_at,
            "offline_replay": False,
        }

    # Try native obscura binary if present
    cli_res = _obscura_cli_fetch(norm_url, timeout, ua_string)
    if cli_res is not None:
        html = cli_res.get("html", "")
        title, text = extract_title_and_text(html)
        status = cli_res.get("status_code", 200)
        return {
            "engine": "obscura-cli",
            "url": norm_url,
            "final_url": cli_res.get("final_url", norm_url),
            "profile": resolved_profile,
            "user_agent": ua_string,
            "status_code": status,
            "title": cli_res.get("title") or title,
            "text": text[:4000],
            "html": html,
            "headers": cli_res.get("headers", {}),
            "redirect_chain": cli_res.get("redirect_chain", [norm_url]),
            "error_code": classify_failure(status, html),
            "captured_at": captured_at,
            "offline_replay": False,
        }

    headers = {
        "User-Agent": ua_string,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-IN,en-US;q=0.9,en;q=0.8",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Upgrade-Insecure-Requests": "1",
    }

    verify_ssl = os.getenv("OBSCURA_VERIFY_SSL", "true").strip().lower() not in {"0", "false", "no", "off"}
    max_redirects = 5

    try:
        async with httpx.AsyncClient(
            follow_redirects=False,
            timeout=httpx.Timeout(timeout),
            verify=verify_ssl,
        ) as client:
            current_url = norm_url
            redirect_chain: List[str] = [current_url]
            resp = None
            for _ in range(max_redirects + 1):
                resp = await client.get(current_url, headers=headers)
                if resp.status_code in {301, 302, 303, 307, 308} and resp.headers.get("location"):
                    next_url = urljoin(current_url, resp.headers["location"])
                    hop_allowed, hop_code = validate_public_http_url(next_url, resolve_dns=True)
                    if not hop_allowed:
                        return {
                            "engine": "obscura",
                            "url": norm_url,
                            "final_url": next_url,
                            "profile": resolved_profile,
                            "user_agent": ua_string,
                            "status_code": resp.status_code,
                            "title": "",
                            "text": "",
                            "html": "",
                            "headers": dict(resp.headers),
                            "redirect_chain": redirect_chain + [next_url],
                            "error_code": hop_code,
                            "error_detail": f"Redirect target rejected by safety policy ({hop_code}).",
                            "captured_at": captured_at,
                            "offline_replay": False,
                        }
                    redirect_chain.append(next_url)
                    current_url = next_url
                    continue
                break

            assert resp is not None
            html = resp.text or ""
            title, text = extract_title_and_text(html)
            error_code = classify_failure(resp.status_code, html)
            return {
                "engine": "obscura",
                "url": norm_url,
                "final_url": str(resp.url),
                "profile": resolved_profile,
                "user_agent": ua_string,
                "status_code": resp.status_code,
                "title": title,
                "text": text[:4000],
                "html": html,
                "headers": dict(resp.headers),
                "redirect_chain": redirect_chain,
                "error_code": error_code,
                "captured_at": captured_at,
                "offline_replay": False,
            }
    except Exception as exc:
        return {
            "engine": "obscura",
            "url": norm_url,
            "final_url": norm_url,
            "profile": resolved_profile,
            "user_agent": ua_string,
            "status_code": None,
            "title": "",
            "text": "",
            "html": "",
            "headers": {},
            "redirect_chain": [norm_url],
            "error_code": classify_failure(None, exc=exc),
            "error_detail": str(exc),
            "captured_at": captured_at,
            "offline_replay": False,
        }
