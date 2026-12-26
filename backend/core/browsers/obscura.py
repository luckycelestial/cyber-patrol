from typing import Any, Dict


async def fetch_first_pass(url: str, user_agent: str = "desktop") -> Dict[str, Any]:
    """Fast, stealthy first-pass HTTP fetcher."""
    return {
        "url": url,
        "user_agent": user_agent,
        "status_code": 200,
        "html": "",
        "headers": {},
    }
