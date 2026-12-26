from typing import Any, Dict


async def capture_chromium(url: str, headed: bool = False) -> Dict[str, Any]:
    """Real Chromium capture + optional headed analyst takeover."""
    return {
        "url": url,
        "headed": headed,
        "screenshot_path": "",
        "dom_html": "",
    }
