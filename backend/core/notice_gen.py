from pathlib import Path
from contracts.schemas import Notice


def generate_section_79_notice(notice: Notice, output_dir: Path) -> Path:
    """DOCX/PDF Section 79(3)(b) takedown notice generator (text/markdown stub)."""
    output_dir.mkdir(parents=True, exist_ok=True)
    out_file = output_dir / f"{notice.notice_id}.txt"
    body = (
        f"NOTICE UNDER {notice.section}\n"
        f"Notice ID: {notice.notice_id}\n"
        f"Target: {notice.target_id}\n"
        f"Recipient: {notice.recipient}\n"
        f"Evidence SHA-256: {notice.evidence_hash}\n"
        f"Generated At: {notice.generated_at.isoformat()}\n"
    )
    out_file.write_text(body, encoding="utf-8")
    return out_file
