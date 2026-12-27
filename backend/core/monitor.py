"""Periodic monitoring scheduler (APScheduler) and change-alert diffing."""

from __future__ import annotations

import hashlib
import os
import re
import socket
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from backend.core.browsers.common import is_offline_replay, is_public_ip, normalize_url, validate_public_http_url
from backend.core.browsers.obscura import fetch_first_pass
from backend.core.db import get_connection, init_db

_scheduler: Optional[AsyncIOScheduler] = None
_UPI_RE = re.compile(r"\b[a-zA-Z0-9.\-_]{2,}@[a-zA-Z]{2,}\b")


def check_target_changes(target_id: str, previous_hash: str, current_hash: str) -> Dict[str, Any]:
    """Periodic re-scan & change-alert diffing."""
    return {
        "target_id": target_id,
        "changed": previous_hash != current_hash,
        "previous_hash": previous_hash,
        "current_hash": current_hash,
    }


def _resolve_ip(url: str) -> str:
    if is_offline_replay():
        return "127.0.0.1-offline"
    allowed, block_code = validate_public_http_url(url, resolve_dns=True)
    if not allowed:
        return block_code or "SSRF_BLOCKED"
    host = urlparse(normalize_url(url)).hostname or ""
    if not host:
        return ""
    try:
        ip_addr = socket.gethostbyname(host)
        return ip_addr if is_public_ip(ip_addr) else "SSRF_BLOCKED"
    except OSError:
        return "DNS_FAILURE"


def _is_blacklisted(conn, target_id: str, upis: List[str]) -> bool:
    row = conn.execute(
        "SELECT 1 FROM blacklist WHERE indicator_type='domain' AND indicator_value=?",
        (target_id,),
    ).fetchone()
    if row:
        return True
    for upi in upis:
        r = conn.execute(
            "SELECT 1 FROM blacklist WHERE indicator_type='upi_id' AND indicator_value=?",
            (upi,),
        ).fetchone()
        if r:
            return True
    return False


async def scan_target(target_id: str, url: str) -> Dict[str, Any]:
    """Re-check a single tracked target for DNS/IP, HTTP status, UPI, and blacklist changes."""
    init_db()
    now = datetime.now(timezone.utc).isoformat()
    ip_addr = _resolve_ip(url)
    res = await fetch_first_pass(url, profile="desktop")
    status_code = res.get("status_code")
    html = res.get("html", "") or ""
    upis = sorted(set(_UPI_RE.findall(html)))
    upi_hash = hashlib.sha256(",".join(upis).encode("utf-8")).hexdigest() if upis else ""
    content_hash = hashlib.sha256(html.encode("utf-8")).hexdigest() if html else ""

    alerts: List[Dict[str, str]] = []
    conn = get_connection()
    try:
        with conn:
            blacklisted = 1 if _is_blacklisted(conn, target_id, upis) else 0
            prev = conn.execute(
                "SELECT * FROM monitored_targets WHERE target_id=?",
                (target_id,),
            ).fetchone()

            if prev is not None:
                if prev["last_ip"] and prev["last_ip"] != ip_addr:
                    alerts.append({"alert_type": "DNS_IP_CHANGE", "details": f"{prev['last_ip']} -> {ip_addr}"})
                if prev["last_status"] is not None and prev["last_status"] != status_code:
                    alerts.append({"alert_type": "HTTP_STATUS_CHANGE", "details": f"{prev['last_status']} -> {status_code}"})
                if prev["last_upi_hash"] and upi_hash and prev["last_upi_hash"] != upi_hash:
                    alerts.append({"alert_type": "UPI_IDENTIFIER_CHANGE", "details": f"Detected UPIs: {', '.join(upis)}"})
                if prev["last_blacklisted"] != blacklisted and blacklisted == 1:
                    alerts.append({"alert_type": "BLACKLIST_HIT", "details": f"{target_id} matched blacklist"})
                if prev["last_content_hash"] and content_hash and prev["last_content_hash"] != content_hash:
                    alerts.append({"alert_type": "CONTENT_CHANGE", "details": "DOM content hash changed"})

            for alert in alerts:
                conn.execute(
                    """
                    INSERT INTO monitor_alerts (target_id, alert_type, details, detected_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (target_id, alert["alert_type"], alert["details"], now),
                )

            conn.execute(
                """
                INSERT INTO monitored_targets (
                    target_id, url, last_ip, last_status, last_upi_hash, last_blacklisted, last_content_hash, last_checked_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(target_id) DO UPDATE SET
                    url=excluded.url,
                    last_ip=excluded.last_ip,
                    last_status=excluded.last_status,
                    last_upi_hash=excluded.last_upi_hash,
                    last_blacklisted=excluded.last_blacklisted,
                    last_content_hash=excluded.last_content_hash,
                    last_checked_at=excluded.last_checked_at
                """,
                (target_id, url, ip_addr, status_code, upi_hash, blacklisted, content_hash, now),
            )
    finally:
        conn.close()

    return {
        "target_id": target_id,
        "url": url,
        "ip": ip_addr,
        "status_code": status_code,
        "error_code": res.get("error_code"),
        "blacklisted": bool(blacklisted),
        "alerts_emitted": alerts,
        "checked_at": now,
    }


async def rescan_all_targets() -> List[Dict[str, Any]]:
    """Re-scan all targets currently registered in `monitored_targets`."""
    init_db()
    conn = get_connection()
    try:
        rows = conn.execute("SELECT target_id, url FROM monitored_targets").fetchall()
    finally:
        conn.close()
    results = []
    for row in rows:
        try:
            results.append(await scan_target(row["target_id"], row["url"]))
        except Exception as exc:
            results.append({
                "target_id": row["target_id"],
                "url": row["url"],
                "status_code": None,
                "error_code": "SCAN_ERROR",
                "error_detail": str(exc),
                "blacklisted": False,
                "alerts_emitted": [],
                "checked_at": datetime.now(timezone.utc).isoformat(),
            })
    return results


def start_scheduler() -> AsyncIOScheduler:
    """Start APScheduler background job for periodic domain monitoring."""
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        return _scheduler
    interval_min = int(os.getenv("MONITOR_INTERVAL_MIN", "15"))
    _scheduler = AsyncIOScheduler()
    _scheduler.add_job(rescan_all_targets, "interval", minutes=interval_min, id="periodic_domain_rescan", replace_existing=True)
    _scheduler.start()
    return _scheduler


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
        _scheduler = None
