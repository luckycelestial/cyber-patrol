"""Browser fetchers and capture engines (Obscura + Rustwright)."""

from __future__ import annotations

from typing import Any, Dict

from backend.core.browsers.obscura import fetch_first_pass
from backend.core.browsers.rustwright import capture_chromium


async def capture(
    url: str,
    profile: str = "desktop",
    headed: bool = False,
    deep: bool = True,
) -> Dict[str, Any]:
    """
    Unified capture interface for Member 2's pipeline.

    Runs Obscura first-pass check (unless skipped), then Rustwright full-page
    Chromium capture when reachable or when `deep=True`.
    """
    first_pass = await fetch_first_pass(url, profile=profile)
    if not deep or first_pass.get("error_code") in {"DNS_FAILURE", "TIMEOUT"}:
        return first_pass

    chromium_res = await capture_chromium(url, headed=headed, profile=profile)
    chromium_res["redirect_chain"] = first_pass.get("redirect_chain", [url])
    return chromium_res


__all__ = ["capture", "fetch_first_pass", "capture_chromium"]
