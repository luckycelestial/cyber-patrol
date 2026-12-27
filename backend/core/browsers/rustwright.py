"""Rustwright: Real Chromium evidence capture + optional headed analyst takeover."""

from __future__ import annotations

import logging
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from backend.core.browsers.common import (
    classify_failure,
    extract_title_and_text,
    get_browser_timeout,
    get_evidence_dir,
    get_profile_config,
    is_offline_replay,
    load_cached_snapshot,
    normalize_url,
    url_to_slug,
    validate_public_http_url,
)
from backend.core.evidence import create_evidence_manifest, sha256_bytes

logger = logging.getLogger(__name__)

BROWSER_SECURITY_LIMITATIONS: List[str] = [
    (
        "Playwright/Rustwright request routing blocks prohibited browser requests at the "
        "application layer, but is not a complete replacement for OS- or container-level "
        "network egress isolation (e.g., firewall rules, VPC policies, or sandboxed namespaces)."
    )
]


def _find_chromium_executable() -> Optional[str]:
    env_bin = os.getenv("CHROMIUM_PATH")
    if env_bin and Path(env_bin).exists():
        return env_bin
    for candidate in ("chromium", "chromium-browser", "google-chrome"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def _make_readonly(path: Path) -> None:
    try:
        os.chmod(path, 0o444)
    except OSError:
        pass


def _record_blocked_event(
    blocked_events: List[Dict[str, Any]],
    *,
    url: str,
    reason_code: str,
    resource_type: str = "unknown",
    method: str = "GET",
    is_navigation: bool = False,
    is_redirect: bool = False,
) -> None:
    event = {
        "url": url,
        "reason_code": reason_code,
        "resource_type": resource_type,
        "method": method,
        "is_navigation": is_navigation,
        "is_redirect": is_redirect,
        "blocked_at": datetime.now(timezone.utc).isoformat(),
    }
    blocked_events.append(event)
    logger.warning(
        "Blocked Chromium request: reason=%s url=%s resource_type=%s method=%s navigation=%s redirect=%s",
        reason_code,
        url,
        resource_type,
        method,
        is_navigation,
        is_redirect,
    )


def _check_browser_request_url(
    url: str,
    *,
    allow_initial_data_url: Optional[str] = None,
    resolve_dns: bool = True,
) -> tuple[bool, Optional[str]]:
    raw = (url or "").strip()
    if not raw:
        return False, "INVALID_URL"

    # Permit only the exact caller-provided data: URL used for passive local tests.
    if allow_initial_data_url and raw == allow_initial_data_url and raw.lower().startswith("data:"):
        return True, None

    scheme = urlparse(raw).scheme.lower()
    if scheme not in {"http", "https"}:
        return False, "BLOCKED_SCHEME"

    return validate_public_http_url(raw, resolve_dns=resolve_dns)


async def handle_browser_route(
    route: Any,
    blocked_events: List[Dict[str, Any]],
    *,
    allow_initial_data_url: Optional[str] = None,
    resolve_dns: bool = True,
) -> None:
    """
    Validate every Chromium outbound request (navigations, redirects, JS redirects,
    meta refreshes, iframes, and subresources) before allowing it to proceed.
    """
    req = route.request
    req_url = str(getattr(req, "url", "") or "")
    resource_type = str(getattr(req, "resource_type", "unknown") or "unknown")
    method = str(getattr(req, "method", "GET") or "GET").upper()
    is_nav_attr = getattr(req, "is_navigation_request", False)
    is_navigation = bool(is_nav_attr() if callable(is_nav_attr) else is_nav_attr)
    is_redirect = getattr(req, "redirected_from", None) is not None

    allowed, reason_code = _check_browser_request_url(
        req_url,
        allow_initial_data_url=allow_initial_data_url,
        resolve_dns=resolve_dns,
    )
    if not allowed:
        _record_blocked_event(
            blocked_events,
            url=req_url,
            reason_code=reason_code or "SSRF_BLOCKED",
            resource_type=resource_type,
            method=method,
            is_navigation=is_navigation,
            is_redirect=is_redirect,
        )
        await route.abort("blockedbyclient")
        return

    await route.continue_()


async def capture_chromium(
    url: str,
    headed: bool = False,
    profile: str = "desktop",
    timeout_sec: Optional[float] = None,
    evidence_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Capture court-ready Chromium evidence using Rustwright.

    Passive-only guardrails:
      - `accept_downloads=False` (downloads disabled)
      - No form submissions or credential entry
      - Strict navigation timeout (`BROWSER_TIMEOUT_SEC`, default 15s)
      - Saves full-page PNG + raw HTML + SHA-256 manifest
    """
    norm_url = normalize_url(url)
    prof = (profile or "desktop").strip().lower()
    prof_cfg = get_profile_config(prof)
    timeout = timeout_sec if timeout_sec is not None else get_browser_timeout()
    out_dir = evidence_dir or get_evidence_dir()
    slug = url_to_slug(norm_url)
    captured_at = datetime.now(timezone.utc).isoformat()

    if is_offline_replay():
        cached = load_cached_snapshot(norm_url, profile=prof)
        if cached is not None:
            html = cached.get("html", "")
            title, _ = extract_title_and_text(html)
            return {
                "engine": "rustwright",
                "url": norm_url,
                "final_url": cached.get("final_url", norm_url),
                "profile": prof,
                "headed": headed,
                "status_code": cached.get("status_code"),
                "title": cached.get("title") or title,
                "screenshot_path": cached.get("screenshot_path", ""),
                "dom_html": html,
                "html_path": "",
                "manifest_path": "",
                "error_code": cached.get("error_code"),
                "captured_at": cached.get("captured_at", captured_at),
                "offline_replay": True,
            }

    # Block unsafe schemes always; enforce public HTTP(S) check for network URLs (allow data: for local passive tests).
    is_data_url = norm_url.lower().startswith("data:")
    if not is_data_url:
        allowed, block_code = _check_browser_request_url(norm_url, resolve_dns=True)
        if not allowed:
            blocked_events: List[Dict[str, Any]] = []
            _record_blocked_event(
                blocked_events,
                url=norm_url,
                reason_code=block_code or "BLOCKED_SCHEME",
                resource_type="document",
                method="GET",
                is_navigation=True,
                is_redirect=False,
            )
            return {
                "engine": "rustwright",
                "url": norm_url,
                "final_url": norm_url,
                "profile": prof,
                "headed": headed,
                "status_code": None,
                "title": "",
                "screenshot_path": "",
                "html_path": "",
                "manifest_path": "",
                "dom_html": "",
                "error_code": block_code,
                "error_detail": f"URL rejected by safety policy ({block_code}).",
                "blocked_requests": blocked_events,
                "security_limitations": list(BROWSER_SECURITY_LIMITATIONS),
                "captured_at": captured_at,
                "offline_replay": False,
            }

    from rustwright.async_api import async_playwright

    out_dir.mkdir(parents=True, exist_ok=True)
    screenshot_path = out_dir / f"{slug}_{prof}.png"
    html_path = out_dir / f"{slug}_{prof}.html"
    exec_path = _find_chromium_executable()
    blocked_events: List[Dict[str, Any]] = []
    allowed_data = norm_url if is_data_url else None

    launch_kwargs: Dict[str, Any] = {"headless": not headed}
    if exec_path:
        launch_kwargs["executable_path"] = exec_path

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(**launch_kwargs)
            try:
                context = await browser.new_context(
                    accept_downloads=False,
                    viewport=prof_cfg["viewport"],
                    user_agent=prof_cfg["user_agent"],
                )

                async def _route_handler(route: Any) -> None:
                    await handle_browser_route(
                        route,
                        blocked_events,
                        allow_initial_data_url=allowed_data,
                        resolve_dns=True,
                    )

                # Intercept ALL requests across pages, frames, iframes, redirects, JS navigations, and subresources.
                await context.route("**/*", _route_handler)

                page = await context.new_page()
                page.set_default_timeout(timeout * 1000)

                # Passive-only guardrail: dismiss dialogs & block unexpected downloads
                page.on("dialog", lambda dialog: dialog.dismiss())

                response = await page.goto(
                    norm_url,
                    wait_until="domcontentloaded",
                    timeout=int(timeout * 1000),
                )
                status_code = response.status if response is not None else None
                final_url = page.url

                # Re-validate final URL after navigation in case of client-side/meta redirect edge cases.
                final_allowed, final_err = _check_browser_request_url(
                    final_url,
                    allow_initial_data_url=allowed_data,
                    resolve_dns=True,
                )
                if not final_allowed:
                    _record_blocked_event(
                        blocked_events,
                        url=final_url,
                        reason_code=final_err or "SSRF_BLOCKED",
                        resource_type="document",
                        method="GET",
                        is_navigation=True,
                        is_redirect=True,
                    )
                    return {
                        "engine": "rustwright",
                        "url": norm_url,
                        "final_url": final_url,
                        "profile": prof,
                        "headed": headed,
                        "status_code": status_code,
                        "title": "",
                        "screenshot_path": "",
                        "html_path": "",
                        "manifest_path": "",
                        "dom_html": "",
                        "error_code": final_err or "SSRF_BLOCKED",
                        "error_detail": f"Final navigation target rejected by safety policy ({final_err}).",
                        "blocked_requests": blocked_events,
                        "security_limitations": list(BROWSER_SECURITY_LIMITATIONS),
                        "captured_at": captured_at,
                        "offline_replay": False,
                    }

                title = await page.title()
                dom_html = await page.content()

                # Remove readonly if overwriting an older capture in dev
                for target_file in (screenshot_path, html_path):
                    if target_file.exists():
                        try:
                            os.chmod(target_file, 0o644)
                        except OSError:
                            pass

                await page.screenshot(path=str(screenshot_path), full_page=True)
                html_path.write_text(dom_html, encoding="utf-8")

                artifacts = [
                    {
                        "type": "screenshot_png",
                        "path": str(screenshot_path),
                        "sha256": sha256_bytes(screenshot_path.read_bytes()),
                    },
                    {
                        "type": "dom_html",
                        "path": str(html_path),
                        "sha256": sha256_bytes(html_path.read_bytes()),
                    },
                ]
                manifest_path = create_evidence_manifest(f"{slug}_{prof}", artifacts, out_dir)
                _make_readonly(screenshot_path)
                _make_readonly(html_path)

                return {
                    "engine": "rustwright",
                    "url": norm_url,
                    "final_url": final_url,
                    "profile": prof,
                    "headed": headed,
                    "status_code": status_code,
                    "title": title,
                    "screenshot_path": str(screenshot_path),
                    "html_path": str(html_path),
                    "manifest_path": str(manifest_path),
                    "dom_html": dom_html,
                    "error_code": classify_failure(status_code, dom_html),
                    "blocked_requests": blocked_events,
                    "security_limitations": list(BROWSER_SECURITY_LIMITATIONS),
                    "captured_at": captured_at,
                    "offline_replay": False,
                }
            finally:
                await browser.close()
    except Exception as exc:
        return {
            "engine": "rustwright",
            "url": norm_url,
            "final_url": norm_url,
            "profile": prof,
            "headed": headed,
            "status_code": None,
            "title": "",
            "screenshot_path": "",
            "html_path": "",
            "manifest_path": "",
            "dom_html": "",
            "error_code": classify_failure(None, exc=exc),
            "error_detail": str(exc),
            "blocked_requests": blocked_events,
            "security_limitations": list(BROWSER_SECURITY_LIMITATIONS),
            "captured_at": captured_at,
            "offline_replay": False,
        }
