from typing import Any, Dict


def check_target_changes(target_id: str, previous_hash: str, current_hash: str) -> Dict[str, Any]:
    """Periodic re-scan & change-alert diffing."""
    return {
        "target_id": target_id,
        "changed": previous_hash != current_hash,
        "previous_hash": previous_hash,
        "current_hash": current_hash,
    }
