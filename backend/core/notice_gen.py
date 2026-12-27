from pathlib import Path
from backend.core.browsers.common import sanitize_filename_stem
from contracts.schemas import Notice


def generate_section_79_notice(notice: Notice, output_dir: Path) -> Path:
    """
    Generate a plain-text DRAFT Section 79(3)(b) takedown notice file.

    Does NOT automatically send/dispatch notices. Requires authorized officer review.
    """
    safe_id = sanitize_filename_stem(notice.notice_id, fallback="")
    if not safe_id:
        raise ValueError("notice_id must contain valid filename characters.")

    output_dir.mkdir(parents=True, exist_ok=True)
    out_file = (output_dir / f"{safe_id}.txt").resolve()
    if out_file.parent != output_dir.resolve():
        raise ValueError("Invalid notice_id path.")

    body = (
        f"STATUS: DRAFT — FOR AUTHORIZED OFFICER REVIEW ONLY (NOT DISPATCHED)\n"
        f"NOTICE UNDER {notice.section}\n"
        f"Notice ID: {notice.notice_id}\n"
        f"Target: {notice.target_id}\n"
        f"Recipient: {notice.recipient}\n"
        f"Evidence SHA-256: {notice.evidence_hash}\n"
        f"Generated At: {notice.generated_at.isoformat()}\n"
        f"\n"
        f"Disclaimer: This is a locally generated draft document. It has not been\n"
        f"electronically transmitted or legally reviewed. An authorized officer must\n"
        f"validate all evidence and legal citations prior to any official issuance.\n"
    )
    out_file.write_text(body, encoding="utf-8")
    return out_file
