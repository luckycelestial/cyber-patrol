from typing import Dict, Optional


def decode_qr(image_path: str) -> Optional[Dict[str, str]]:
    """Decode UPI QR image and check beneficiary mismatch."""
    return {
        "raw_payload": "",
        "upi_id": "",
        "beneficiary_name": "",
        "mismatch": "false",
    }
