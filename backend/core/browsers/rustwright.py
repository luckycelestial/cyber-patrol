"""Rustwright: Real Chromium evidence capture + optional headed analyst takeover."""

from __future__ import annotations

import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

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
)
from backend.core.evidence import create_evidence_manifest, sha256_bytes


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

    from rustwright.async_api import async_playwright

    out_dir.mkdir(parents=True, exist_ok=True)
    screenshot_path = out_dir / f"{slug}_{prof}.png"
    html_path = out_dir / f"{slug}_{prof}.html"
    exec_path = _find_chromium_executable()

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
            "captured_at": captured_at,
            "offline_replay": False,
        }
