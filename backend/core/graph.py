"""LangGraph StateGraph orchestration for Cyber-Patrol complaint triage."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Literal, Tuple, TypedDict

from langgraph.graph import END, START, StateGraph

from backend.ai.classifier import classify_fraud
from backend.ai.extractor import extract_indicators
from backend.core.db import get_connection
from backend.core.domain_intel import enrich_domain, extract_and_validate_domain
from backend.core.scorer import compute_risk_score, explain_risk_score
from contracts.schemas import Complaint, Indicator, IndicatorType, VerificationStatus

EXPECTED_NODE_NAMES: Tuple[str, ...] = (
    "validate_complaint",
    "extract_indicators",
    "blacklist_correlation",
    "classify_fraud",
    "assess_risk",
    "persist_investigation",
    "finalize_investigation",
)
OPTIONAL_NODE_NAMES: Tuple[str, ...] = ("domain_enrichment",)


class InvestigationState(TypedDict, total=False):
    """Shared typed state flowing across all LangGraph triage nodes."""

    complaint_id: str
    complaint: Complaint
    narrative: str
    indicators: List[Indicator]
    blacklist_matches: List[Dict[str, str]]
    classification: Dict[str, str]
    domain_intel: List[Dict[str, Any]]
    red_flags: List[str]
    risk_assessment: Dict[str, Any]
    investigation_status: str
    officer_review_status: str
    errors: List[str]
    execution_metadata: Dict[str, Any]
    result: Dict[str, Any]


class PipelineExecutionError(RuntimeError):
    """Raised when a critical LangGraph investigation node fails."""

    def __init__(self, errors: List[str], http_status: int = 500, state: Dict[str, Any] | None = None):
        super().__init__("; ".join(errors) if errors else "Investigation pipeline failed.")
        self.errors = errors
        self.http_status = http_status
        self.state = state or {}


def _record_node(state: InvestigationState, node_name: str, extra: Dict[str, Any] | None = None) -> Dict[str, Any]:
    meta = dict(state.get("execution_metadata") or {})
    executed = list(meta.get("nodes_executed") or [])
    executed.append(node_name)
    meta["nodes_executed"] = executed
    meta["last_node"] = node_name
    if extra:
        meta.update(extra)
    return meta


def _merge_indicators(
    extracted: List[Indicator], provided: List[Indicator]
) -> List[Indicator]:
    """Merge caller-supplied and extracted indicators, deduplicating by (type, normalized value)."""
    merged: Dict[Tuple[str, str], Indicator] = {}
    for ind in provided:
        key = (ind.type.value, ind.value.strip().lower())
        if key not in merged:
            merged[key] = ind
    for ind in extracted:
        key = (ind.type.value, ind.value.strip().lower())
        if key not in merged:
            merged[key] = ind
    return list(merged.values())


def validate_complaint_node(state: InvestigationState) -> Dict[str, Any]:
    """Validate incoming complaint and initialize shared investigation state."""
    complaint = state.get("complaint")
    errors: List[str] = list(state.get("errors") or [])
    started_at = datetime.now(timezone.utc).isoformat()

    if not isinstance(complaint, Complaint):
        errors.append("Invalid complaint input: expected a Complaint instance.")
        return {
            "complaint_id": "",
            "narrative": "",
            "indicators": [],
            "blacklist_matches": [],
            "classification": {},
            "red_flags": [],
            "risk_assessment": {},
            "investigation_status": "failed",
            "officer_review_status": VerificationStatus.PENDING.value,
            "errors": errors,
            "execution_metadata": _record_node(
                state,
                "validate_complaint",
                {"started_at": started_at, "validation_error": True},
            ),
        }

    if not complaint.id.strip():
        errors.append("Complaint id must not be empty.")
    elif len(complaint.id.strip()) > 128:
        errors.append("Complaint id must be 128 characters or fewer.")
    if complaint.amount_inr is not None and complaint.amount_inr < 0:
        errors.append("amount_inr must be non-negative.")

    validation_failed = bool(errors)
    return {
        "complaint_id": complaint.id,
        "narrative": complaint.narrative,
        "indicators": [],
        "blacklist_matches": [],
        "classification": {},
        "red_flags": [],
        "risk_assessment": {},
        "investigation_status": "failed" if validation_failed else "in_progress",
        "officer_review_status": VerificationStatus.PENDING.value,
        "errors": errors,
        "execution_metadata": _record_node(
            state,
            "validate_complaint",
            {"started_at": started_at, "validation_error": validation_failed},
        ),
    }


def extract_indicators_node(state: InvestigationState) -> Dict[str, Any]:
    """Extract indicators from narrative and merge with caller-supplied indicators."""
    complaint = state["complaint"]
    try:
        extracted = extract_indicators(state.get("narrative", ""))
        indicators = _merge_indicators(extracted, complaint.indicators)
        return {
            "indicators": indicators,
            "execution_metadata": _record_node(
                state,
                "extract_indicators",
                {
                    "extracted_count": len(extracted),
                    "provided_count": len(complaint.indicators),
                    "merged_indicator_count": len(indicators),
                },
            ),
        }
    except Exception as exc:
        errors = list(state.get("errors") or [])
        errors.append(f"Indicator extraction failed: {exc}")
        return {
            "indicators": list(complaint.indicators),
            "investigation_status": "failed",
            "errors": errors,
            "execution_metadata": _record_node(state, "extract_indicators"),
        }


def blacklist_correlation_node(state: InvestigationState) -> Dict[str, Any]:
    """Correlate merged indicators against SQLite blacklist using exact parameterized matches."""
    indicators = state.get("indicators") or []
    matches: List[Dict[str, str]] = []
    red_flags: List[str] = list(state.get("red_flags") or [])

    conn = get_connection()
    try:
        for ind in indicators:
            row = conn.execute(
                """
                SELECT indicator_type, indicator_value FROM blacklist
                WHERE indicator_type = ? AND indicator_value = ?
                LIMIT 1
                """,
                (ind.type.value, ind.value),
            ).fetchone()
            if row is not None:
                matches.append({
                    "indicator_type": row["indicator_type"],
                    "indicator_value": row["indicator_value"],
                })
    except Exception as exc:
        errors = list(state.get("errors") or [])
        errors.append(f"Blacklist correlation failed: {exc}")
        return {
            "blacklist_matches": matches,
            "red_flags": red_flags,
            "investigation_status": "failed",
            "errors": errors,
            "execution_metadata": _record_node(state, "blacklist_correlation"),
        }
    finally:
        conn.close()

    if matches and "blacklist_hit" not in red_flags:
        red_flags.append("blacklist_hit")

    return {
        "blacklist_matches": matches,
        "red_flags": red_flags,
        "execution_metadata": _record_node(
            state,
            "blacklist_correlation",
            {"blacklist_match_count": len(matches)},
        ),
    }


def classify_fraud_node(state: InvestigationState) -> Dict[str, Any]:
    """Run existing deterministic classifier and include exact blacklist match evidence."""
    try:
        classification = dict(classify_fraud(state.get("narrative", ""), state.get("indicators") or []))
        if state.get("blacklist_matches"):
            classification["explanation"] = (
                f"{classification.get('explanation', '')} "
                "Exact blacklist match found ('blacklist_hit')."
            ).strip()
        else:
            classification["explanation"] = (
                f"{classification.get('explanation', '')} "
                "No exact blacklist matches found."
            ).strip()
        return {
            "classification": classification,
            "execution_metadata": _record_node(state, "classify_fraud"),
        }
    except Exception as exc:
        errors = list(state.get("errors") or [])
        errors.append(f"Fraud classification failed: {exc}")
        return {
            "investigation_status": "failed",
            "errors": errors,
            "execution_metadata": _record_node(state, "classify_fraud"),
        }


def _extract_candidate_domains(indicators: List[Indicator]) -> List[str]:
    """Collect unique normalized hostnames from domain and URL indicators."""
    domains: List[str] = []
    seen = set()
    for ind in indicators:
        if ind.type not in {IndicatorType.DOMAIN, IndicatorType.URL}:
            continue
        host, err = extract_and_validate_domain(ind.value)
        key = (host or ind.value.strip().lower())
        if key and key not in seen:
            seen.add(key)
            # Keep original value when blocked/invalid so policy block is recorded transparently.
            domains.append(host if not err and host else ind.value.strip())
    return domains


def enrich_domains_node(state: InvestigationState) -> Dict[str, Any]:
    """
    Enrich domain/URL indicators safely via WHOIS/RDAP, DNS, IP/ASN, and pinned-IP SSL checks.

    Partial or full enrichment failures are recorded as warnings and do not crash the investigation.
    """
    indicators = state.get("indicators") or []
    candidates = _extract_candidate_domains(indicators)
    intel_results: List[Dict[str, Any]] = []
    warnings: List[str] = []
    red_flags: List[str] = list(state.get("red_flags") or [])

    for domain in candidates[:5]:
        try:
            info = enrich_domain(domain)
            intel_results.append(info)
            if info.get("errors"):
                warnings.extend(f"{domain}: {e}" for e in info["errors"])

            age_days = info.get("whois_age_days")
            if isinstance(age_days, int) and 0 <= age_days < 30:
                if "newly_registered_domain" not in red_flags:
                    red_flags.append("newly_registered_domain")

            ssl_info = info.get("ssl") or {}
            if ssl_info.get("hostname_verified") is False and "SSL_VERIFICATION_FAILED" in (info.get("errors") or []):
                if "ssl_mismatch" not in red_flags:
                    red_flags.append("ssl_mismatch")
        except Exception as exc:
            warnings.append(f"{domain}: ENRICHMENT_EXCEPTION:{type(exc).__name__}")

    return {
        "domain_intel": intel_results,
        "red_flags": red_flags,
        "execution_metadata": _record_node(
            state,
            "domain_enrichment",
            {
                "domains_checked": len(intel_results),
                "domain_intel_warnings": warnings,
            },
        ),
    }


def assess_risk_node(state: InvestigationState) -> Dict[str, Any]:
    """Compute overall_risk and payment_risk from configured weights and evidence-based red flags."""
    try:
        red_flags = list(state.get("red_flags") or [])
        scores = compute_risk_score(red_flags=red_flags)
        explanation_detail = explain_risk_score(red_flags=red_flags)
        classification = state.get("classification") or {}
        assessed_at = datetime.now(timezone.utc).isoformat()
        status = VerificationStatus.PENDING.value
        risk_assessment = {
            "overall_risk": scores["overall_risk"],
            "payment_risk": scores["payment_risk"],
            "risk_tier": explanation_detail["risk_tier"],
            "contributions": explanation_detail["contributions"],
            "fraud_type": classification.get("fraud_type", "suspected_scam"),
            "explanation": classification.get("explanation", ""),
            "red_flags": red_flags,
            "status": status,
            "assessed_at": assessed_at,
        }
        return {
            "risk_assessment": risk_assessment,
            "officer_review_status": status,
            "execution_metadata": _record_node(state, "assess_risk"),
        }
    except Exception as exc:
        errors = list(state.get("errors") or [])
        errors.append(f"Risk scoring failed: {exc}")
        return {
            "investigation_status": "failed",
            "errors": errors,
            "execution_metadata": _record_node(state, "assess_risk"),
        }


def persist_investigation_node(state: InvestigationState) -> Dict[str, Any]:
    """Atomically persist complaint, merged indicators, risk assessment, and domain intel into SQLite."""
    complaint = state["complaint"]
    indicators = state.get("indicators") or []
    domain_intel = state.get("domain_intel") or []
    risk_assessment = state.get("risk_assessment") or {}
    red_flags = list(state.get("red_flags") or [])
    status = VerificationStatus.PENDING.value

    conn = get_connection()
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO complaints (id, source, narrative, reported_at, amount_inr)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    source = excluded.source,
                    narrative = excluded.narrative,
                    reported_at = excluded.reported_at,
                    amount_inr = excluded.amount_inr
                """,
                (
                    complaint.id,
                    complaint.source,
                    complaint.narrative,
                    complaint.reported_at.isoformat(),
                    complaint.amount_inr,
                ),
            )

            conn.execute(
                "DELETE FROM complaint_indicators WHERE complaint_id = ?",
                (complaint.id,),
            )
            for ind in indicators:
                conn.execute(
                    """
                    INSERT INTO complaint_indicators (
                        complaint_id,
                        indicator_type,
                        indicator_value,
                        confidence,
                        source,
                        metadata_json
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        complaint.id,
                        ind.type.value,
                        ind.value,
                        ind.confidence,
                        ind.source,
                        json.dumps(ind.metadata),
                    ),
                )

            conn.execute(
                "DELETE FROM domain_intel WHERE complaint_id = ?",
                (complaint.id,),
            )
            for intel in domain_intel:
                conn.execute(
                    """
                    INSERT INTO domain_intel (
                        complaint_id,
                        domain,
                        status,
                        whois_age_days,
                        dns_a_json,
                        dns_aaaa_json,
                        dns_mx_json,
                        dns_ns_json,
                        asn,
                        ssl_issuer,
                        ssl_json,
                        errors_json,
                        provenance_json,
                        checked_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(complaint_id, domain) DO UPDATE SET
                        status = excluded.status,
                        whois_age_days = excluded.whois_age_days,
                        dns_a_json = excluded.dns_a_json,
                        dns_aaaa_json = excluded.dns_aaaa_json,
                        dns_mx_json = excluded.dns_mx_json,
                        dns_ns_json = excluded.dns_ns_json,
                        asn = excluded.asn,
                        ssl_issuer = excluded.ssl_issuer,
                        ssl_json = excluded.ssl_json,
                        errors_json = excluded.errors_json,
                        provenance_json = excluded.provenance_json,
                        checked_at = excluded.checked_at
                    """,
                    (
                        complaint.id,
                        intel.get("domain", ""),
                        intel.get("status", "unknown"),
                        intel.get("whois_age_days"),
                        json.dumps(intel.get("dns_a", [])),
                        json.dumps(intel.get("dns_aaaa", [])),
                        json.dumps(intel.get("dns_mx", [])),
                        json.dumps(intel.get("dns_ns", [])),
                        intel.get("asn"),
                        intel.get("ssl_issuer"),
                        json.dumps(intel.get("ssl", {})),
                        json.dumps(intel.get("errors", [])),
                        json.dumps(intel.get("provenance", {})),
                        intel.get("checked_at", datetime.now(timezone.utc).isoformat()),
                    ),
                )

            conn.execute(
                """
                INSERT INTO risk_assessments (
                    complaint_id,
                    overall_risk,
                    payment_risk,
                    fraud_type,
                    explanation,
                    red_flags_json,
                    status,
                    assessed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(complaint_id) DO UPDATE SET
                    overall_risk = excluded.overall_risk,
                    payment_risk = excluded.payment_risk,
                    fraud_type = excluded.fraud_type,
                    explanation = excluded.explanation,
                    red_flags_json = excluded.red_flags_json,
                    status = excluded.status,
                    assessed_at = excluded.assessed_at
                """,
                (
                    complaint.id,
                    risk_assessment["overall_risk"],
                    risk_assessment["payment_risk"],
                    risk_assessment["fraud_type"],
                    risk_assessment.get("explanation", ""),
                    json.dumps(red_flags),
                    status,
                    risk_assessment["assessed_at"],
                ),
            )
        return {
            "execution_metadata": _record_node(
                state,
                "persist_investigation",
                {"persisted": True},
            ),
        }
    except Exception as exc:
        errors = list(state.get("errors") or [])
        errors.append(f"Database persistence failed: {exc}")
        return {
            "investigation_status": "failed",
            "errors": errors,
            "execution_metadata": _record_node(
                state,
                "persist_investigation",
                {"persisted": False},
            ),
        }
    finally:
        conn.close()


def finalize_investigation_node(state: InvestigationState) -> Dict[str, Any]:
    """Assemble final investigation response while preserving PENDING officer review status."""
    errors = list(state.get("errors") or [])
    completed_at = datetime.now(timezone.utc).isoformat()
    officer_status = VerificationStatus.PENDING.value
    indicators = state.get("indicators") or []
    classification = state.get("classification") or {}
    risk_assessment = state.get("risk_assessment") or {}
    red_flags = list(state.get("red_flags") or [])

    if errors or state.get("investigation_status") == "failed":
        meta = _record_node(state, "finalize_investigation", {"completed_at": completed_at})
        return {
            "investigation_status": "failed",
            "officer_review_status": officer_status,
            "execution_metadata": meta,
            "result": {
                "complaint_id": state.get("complaint_id", ""),
                "status": "failed",
                "errors": errors,
                "execution_metadata": meta,
            },
        }

    meta = _record_node(state, "finalize_investigation", {"completed_at": completed_at})
    return {
        "investigation_status": "completed",
        "officer_review_status": officer_status,
        "execution_metadata": meta,
        "result": {
            "complaint_id": state["complaint_id"],
            "indicators": [ind.model_dump(mode="json") for ind in indicators],
            "classification": classification,
            "risk": {
                "overall_risk": risk_assessment["overall_risk"],
                "payment_risk": risk_assessment["payment_risk"],
            },
            "red_flags": red_flags,
            "status": officer_status,
        },
    }


def _route_after_validation(state: InvestigationState) -> Literal["extract_indicators", "finalize_investigation"]:
    if state.get("errors") or state.get("investigation_status") == "failed":
        return "finalize_investigation"
    return "extract_indicators"


def _route_after_extraction(
    state: InvestigationState,
) -> Literal["blacklist_correlation", "classify_fraud", "finalize_investigation"]:
    if state.get("errors") or state.get("investigation_status") == "failed":
        return "finalize_investigation"
    if not state.get("indicators"):
        return "classify_fraud"
    return "blacklist_correlation"


def _route_after_classification(
    state: InvestigationState,
) -> Literal["domain_enrichment", "assess_risk", "finalize_investigation"]:
    if state.get("errors") or state.get("investigation_status") == "failed":
        return "finalize_investigation"
    if _extract_candidate_domains(state.get("indicators") or []):
        return "domain_enrichment"
    return "assess_risk"


def _route_on_error(next_node: str):
    def _router(state: InvestigationState) -> str:
        if state.get("errors") or state.get("investigation_status") == "failed":
            return "finalize_investigation"
        return next_node

    return _router


def build_investigation_graph() -> StateGraph:
    """Construct the Cyber-Patrol LangGraph StateGraph definition."""
    graph = StateGraph(InvestigationState)

    graph.add_node("validate_complaint", validate_complaint_node)
    graph.add_node("extract_indicators", extract_indicators_node)
    graph.add_node("blacklist_correlation", blacklist_correlation_node)
    graph.add_node("classify_fraud", classify_fraud_node)
    graph.add_node("domain_enrichment", enrich_domains_node)
    graph.add_node("assess_risk", assess_risk_node)
    graph.add_node("persist_investigation", persist_investigation_node)
    graph.add_node("finalize_investigation", finalize_investigation_node)

    graph.add_edge(START, "validate_complaint")
    graph.add_conditional_edges(
        "validate_complaint",
        _route_after_validation,
        {
            "extract_indicators": "extract_indicators",
            "finalize_investigation": "finalize_investigation",
        },
    )
    graph.add_conditional_edges(
        "extract_indicators",
        _route_after_extraction,
        {
            "blacklist_correlation": "blacklist_correlation",
            "classify_fraud": "classify_fraud",
            "finalize_investigation": "finalize_investigation",
        },
    )
    graph.add_conditional_edges(
        "blacklist_correlation",
        _route_on_error("classify_fraud"),
        {
            "classify_fraud": "classify_fraud",
            "finalize_investigation": "finalize_investigation",
        },
    )
    graph.add_conditional_edges(
        "classify_fraud",
        _route_after_classification,
        {
            "domain_enrichment": "domain_enrichment",
            "assess_risk": "assess_risk",
            "finalize_investigation": "finalize_investigation",
        },
    )
    graph.add_conditional_edges(
        "domain_enrichment",
        _route_on_error("assess_risk"),
        {
            "assess_risk": "assess_risk",
            "finalize_investigation": "finalize_investigation",
        },
    )
    graph.add_conditional_edges(
        "assess_risk",
        _route_on_error("persist_investigation"),
        {
            "persist_investigation": "persist_investigation",
            "finalize_investigation": "finalize_investigation",
        },
    )
    graph.add_edge("persist_investigation", "finalize_investigation")
    graph.add_edge("finalize_investigation", END)
    return graph


def compile_investigation_graph():
    """Compile the Cyber-Patrol investigation StateGraph into an executable runnable."""
    return build_investigation_graph().compile()


investigation_graph = compile_investigation_graph()


def run_triage_pipeline(complaint: Complaint) -> Dict[str, Any]:
    """Execute the compiled LangGraph investigation workflow for a Complaint."""
    initial_state: InvestigationState = {
        "complaint": complaint,
        "errors": [],
        "execution_metadata": {"orchestrator": "langgraph_state_graph", "nodes_executed": []},
    }
    final_state = investigation_graph.invoke(initial_state)

    if final_state.get("investigation_status") == "failed" or final_state.get("errors"):
        meta = final_state.get("execution_metadata") or {}
        http_status = 400 if meta.get("validation_error") else 500
        raise PipelineExecutionError(
            list(final_state.get("errors") or ["Investigation pipeline failed."]),
            http_status=http_status,
            state=final_state,
        )

    return final_state["result"]
