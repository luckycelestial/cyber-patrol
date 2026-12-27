"""Normalized Desktop vs. Mobile User-Agent cloaking detection (passive analysis only)."""

from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Set
from urllib.parse import urlparse

_WHITESPACE_RE = re.compile(r"\s+")
_UPI_RE = re.compile(r"\b[a-zA-Z0-9.\-_]{2,256}@[a-zA-Z]{2,64}\b")


class _StructuralParser(HTMLParser):
    """Passive HTML parser extracting title, visible text, DOM tags, forms, links, and scripts."""

    def __init__(self) -> None:
        super().__init__()
        self._skip = False
        self._in_title = False
        self.title_parts: List[str] = []
        self.text_parts: List[str] = []
        self.tag_counts: Counter[str] = Counter()
        self.form_actions: List[str] = []
        self.password_inputs: int = 0
        self.links: Set[str] = set()
        self.external_scripts: Set[str] = set()
        self.inline_script_count: int = 0
        self.iframe_count: int = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        self.tag_counts[t] += 1
        attr_map = {k.lower(): (v or "").strip() for k, v in attrs}

        if t in {"script", "style", "noscript"}:
            self._skip = True
        elif t == "title":
            self._in_title = True

        if t == "form":
            self.form_actions.append(attr_map.get("action", ""))
        elif t == "input" and attr_map.get("type", "").lower() == "password":
            self.password_inputs += 1
        elif t == "a" and attr_map.get("href"):
            href = attr_map["href"]
            if href.lower().startswith(("http://", "https://", "upi:")):
                self.links.add(href)
        elif t == "script":
            src = attr_map.get("src", "")
            if src:
                self.external_scripts.add(src)
            else:
                self.inline_script_count += 1
        elif t == "iframe":
            self.iframe_count += 1

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in {"script", "style", "noscript"}:
            self._skip = False
        elif t == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        cleaned = _WHITESPACE_RE.sub(" ", data).strip()
        if not cleaned:
            return
        if self._in_title:
            self.title_parts.append(cleaned)
        self.text_parts.append(cleaned)


def _analyze_html(html: str) -> Dict[str, Any]:
    parser = _StructuralParser()
    try:
        parser.feed(html or "")
    except Exception:
        pass
    title = _WHITESPACE_RE.sub(" ", " ".join(parser.title_parts)).strip()
    text = _WHITESPACE_RE.sub(" ", " ".join(parser.text_parts)).strip()
    upis = sorted(set(_UPI_RE.findall(html or "")))
    return {
        "title": title,
        "text": text,
        "tag_counts": dict(parser.tag_counts),
        "form_count": parser.tag_counts.get("form", 0),
        "form_actions": sorted(parser.form_actions),
        "password_inputs": parser.password_inputs,
        "links": sorted(parser.links),
        "external_scripts": sorted(parser.external_scripts),
        "inline_script_count": parser.inline_script_count,
        "iframe_count": parser.iframe_count,
        "upis": upis,
    }


def _host_of(url: Optional[str]) -> str:
    if not url:
        return ""
    return (urlparse(url).hostname or "").lower()


def diff_user_agents(
    desktop_html: str,
    mobile_html: str,
    desktop_status: Optional[int] = None,
    mobile_status: Optional[int] = None,
    desktop_final_url: Optional[str] = None,
    mobile_final_url: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Compare normalized Desktop vs. Mobile responses passively for cloaking indicators.

    Does not execute JavaScript, submit forms, enter credentials, or interact with target pages.
    Preserves backward-compatible keys (`cloaking_detected`, `desktop_len`, `mobile_len`).
    """
    d_info = _analyze_html(desktop_html or "")
    m_info = _analyze_html(mobile_html or "")

    reasons: List[str] = []
    suspicious_deltas: Dict[str, Any] = {}

    # 1. HTTP status difference
    if desktop_status is not None and mobile_status is not None and desktop_status != mobile_status:
        reasons.append(f"HTTP status mismatch (desktop={desktop_status}, mobile={mobile_status})")
        suspicious_deltas["status_mismatch"] = {"desktop": desktop_status, "mobile": mobile_status}

    # 2. Final redirect destination difference
    if desktop_final_url and mobile_final_url:
        d_norm = desktop_final_url.rstrip("/")
        m_norm = mobile_final_url.rstrip("/")
        if d_norm != m_norm:
            reasons.append(
                f"Redirect destination mismatch (desktop='{desktop_final_url}', mobile='{mobile_final_url}')"
            )
            suspicious_deltas["redirect_mismatch"] = {
                "desktop": desktop_final_url,
                "mobile": mobile_final_url,
                "cross_domain": _host_of(desktop_final_url) != _host_of(mobile_final_url),
            }

    # 3. Title mismatch
    if d_info["title"].lower() != m_info["title"].lower():
        reasons.append(f"Page title mismatch (desktop='{d_info['title']}', mobile='{m_info['title']}')")
        suspicious_deltas["title_mismatch"] = {"desktop": d_info["title"], "mobile": m_info["title"]}

    # 4. Normalized visible text similarity
    d_text = d_info["text"].lower()
    m_text = m_info["text"].lower()
    if d_text == m_text:
        text_similarity = 1.0
    elif not d_text or not m_text:
        text_similarity = 0.0
    else:
        text_similarity = round(SequenceMatcher(None, d_text, m_text).ratio(), 4)

    if text_similarity < 0.7:
        reasons.append(f"Significant visible content difference (similarity={text_similarity:.2f})")

    # 5. DOM tag structure similarity
    all_tags = set(d_info["tag_counts"]) | set(m_info["tag_counts"])
    if not all_tags:
        dom_similarity = 1.0
    else:
        shared = sum(min(d_info["tag_counts"].get(t, 0), m_info["tag_counts"].get(t, 0)) for t in all_tags)
        total = sum(max(d_info["tag_counts"].get(t, 0), m_info["tag_counts"].get(t, 0)) for t in all_tags)
        dom_similarity = round(shared / total, 4) if total else 1.0

    # 6. Suspicious element deltas: forms, password fields, scripts, iframes, links, UPIs
    if d_info["form_count"] != m_info["form_count"] or d_info["form_actions"] != m_info["form_actions"]:
        reasons.append(
            f"Form difference (desktop={d_info['form_count']}, mobile={m_info['form_count']})"
        )
        suspicious_deltas["form_delta"] = {
            "desktop_count": d_info["form_count"],
            "mobile_count": m_info["form_count"],
            "desktop_actions": d_info["form_actions"],
            "mobile_actions": m_info["form_actions"],
        }

    if d_info["password_inputs"] != m_info["password_inputs"]:
        reasons.append(
            f"Password input difference (desktop={d_info['password_inputs']}, mobile={m_info['password_inputs']})"
        )
        suspicious_deltas["password_input_delta"] = {
            "desktop": d_info["password_inputs"],
            "mobile": m_info["password_inputs"],
        }

    added_scripts = sorted(set(m_info["external_scripts"]) - set(d_info["external_scripts"]))
    removed_scripts = sorted(set(d_info["external_scripts"]) - set(m_info["external_scripts"]))
    if added_scripts or removed_scripts or d_info["inline_script_count"] != m_info["inline_script_count"]:
        reasons.append(
            f"Script difference (mobile_added_external={len(added_scripts)}, desktop_only_external={len(removed_scripts)})"
        )
        suspicious_deltas["script_delta"] = {
            "mobile_added_external": added_scripts,
            "desktop_only_external": removed_scripts,
            "desktop_inline": d_info["inline_script_count"],
            "mobile_inline": m_info["inline_script_count"],
        }

    added_links = sorted(set(m_info["links"]) - set(d_info["links"]))
    removed_links = sorted(set(d_info["links"]) - set(m_info["links"]))
    upi_only_mobile = sorted(set(m_info["upis"]) - set(d_info["upis"]))
    if upi_only_mobile:
        reasons.append(f"UPI IDs present only on mobile: {', '.join(upi_only_mobile)}")
        suspicious_deltas["mobile_only_upis"] = upi_only_mobile
    if added_links or removed_links:
        suspicious_deltas["link_delta"] = {
            "mobile_added_count": len(added_links),
            "desktop_only_count": len(removed_links),
            "mobile_added_sample": added_links[:10],
            "desktop_only_sample": removed_links[:10],
        }
        if abs(len(added_links) - len(removed_links)) >= 1 and (
            any(u.lower().startswith("upi:") for u in added_links) or text_similarity < 0.85
        ):
            reasons.append(
                f"Suspicious link difference (mobile_added={len(added_links)}, desktop_only={len(removed_links)})"
            )

    if d_info["iframe_count"] != m_info["iframe_count"]:
        reasons.append(f"Iframe count difference (desktop={d_info['iframe_count']}, mobile={m_info['iframe_count']})")
        suspicious_deltas["iframe_delta"] = {"desktop": d_info["iframe_count"], "mobile": m_info["iframe_count"]}

    cloaking_detected = bool(reasons)
    return {
        "cloaking_detected": cloaking_detected,
        "desktop_len": len(desktop_html or ""),
        "mobile_len": len(mobile_html or ""),
        "text_similarity": text_similarity,
        "dom_similarity": dom_similarity,
        "desktop_title": d_info["title"],
        "mobile_title": m_info["title"],
        "reasons": reasons,
        "differences": suspicious_deltas,
        "limitations": [
            "Static HTML/DOM comparison only; JavaScript-rendered cloaking requires browser capture."
        ],
    }
