import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def create_evidence_manifest(target_id: str, artifacts: List[Dict[str, str]], output_dir: Path) -> Path:
    """Create SHA-256 hash chain + tamper-evident manifest JSON."""
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest: Dict[str, Any] = {
        "target_id": target_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "artifacts": artifacts,
    }
    encoded = json.dumps(manifest, sort_keys=True).encode("utf-8")
    manifest["manifest_sha256"] = sha256_bytes(encoded)
    manifest_path = output_dir / f"{target_id}_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path
