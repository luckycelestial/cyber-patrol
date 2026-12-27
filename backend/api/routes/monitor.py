from fastapi import APIRouter
from backend.core.db import get_connection
from backend.core.monitor import rescan_all_targets

router = APIRouter()


@router.post("/rescan")
async def trigger_rescan():
    """Manual Re-scan Now endpoint for periodic domain monitoring."""
    results = await rescan_all_targets()
    return {"rescanned": len(results), "results": results}


@router.get("/alerts")
def list_alerts(limit: int = 50):
    """Return recent change alerts emitted by the periodic monitor."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, target_id, alert_type, details, detected_at FROM monitor_alerts ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return {"alerts": [dict(r) for r in rows]}
