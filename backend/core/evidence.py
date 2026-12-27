import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from backend.core.browsers.common import sanitize_filename_stem


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def create_evidence_manifest(target_id: str, artifacts: List[Dict[str, str]], output_dir: Path) -> Path:
    """
    Create a SHA-256 integrity manifest JSON for captured artifacts.

    Note: A plain SHA-256 hash supports local integrity verification against accidental
    or direct modification; it does not by itself provide legal chain-of-custody,
    digital signatures, or trusted third-party timestamping.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    safe_target_id = sanitize_filename_stem(target_id, fallback="target")
    manifest: Dict[str, Any] = {
        "target_id": target_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "artifacts": artifacts,
    }
    encoded = json.dumps(manifest, sort_keys=True).encode("utf-8")
    manifest["manifest_sha256"] = sha256_bytes(encoded)
    manifest_path = (output_dir / f"{safe_target_id}_manifest.json").resolve()
    if manifest_path.parent != output_dir.resolve():
        raise ValueError("Invalid target_id for evidence manifest path.")
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path


def verify_evidence_manifest(manifest_path: Path) -> Dict[str, Any]:
    """Verify a manifest's own SHA-256 hash and each referenced artifact's SHA-256 digest."""
    if not manifest_path.exists():
        return {"valid": False, "manifest_valid": False, "reason": "Manifest file not found.", "artifacts": []}

    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"valid": False, "manifest_valid": False, "reason": f"Invalid manifest JSON: {exc}", "artifacts": []}

    recorded_hash = raw.get("manifest_sha256")
    payload = {k: v for k, v in raw.items() if k != "manifest_sha256"}
    computed_manifest_hash = sha256_bytes(json.dumps(payload, sort_keys=True).encode("utf-8"))
    manifest_valid = bool(recorded_hash) and computed_manifest_hash == recorded_hash

    artifact_results: List[Dict[str, Any]] = []
    all_artifacts_valid = True
    for artifact in raw.get("artifacts", []):
        art_path_str = artifact.get("path", "")
        expected_sha = artifact.get("sha256", "")
        art_path = Path(art_path_str)
        if not art_path_str or not art_path.exists() or not art_path.is_file():
            all_artifacts_valid = False
            artifact_results.append({
                "type": artifact.get("type", "unknown"),
                "path": art_path_str,
                "exists": False,
                "valid": False,
                "expected_sha256": expected_sha,
                "actual_sha256": None,
            })
            continue
        actual_sha = sha256_file(art_path)
        matches = bool(expected_sha) and actual_sha == expected_sha
        if not matches:
            all_artifacts_valid = False
        artifact_results.append({
            "type": artifact.get("type", "unknown"),
            "path": art_path_str,
            "exists": True,
            "valid": matches,
            "expected_sha256": expected_sha,
            "actual_sha256": actual_sha,
        })

    return {
        "valid": manifest_valid and all_artifacts_valid,
        "manifest_valid": manifest_valid,
        "recorded_manifest_sha256": recorded_hash,
        "computed_manifest_sha256": computed_manifest_hash,
        "artifacts": artifact_results,
    }
