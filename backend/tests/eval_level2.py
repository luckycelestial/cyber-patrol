"""Level 2 operational evaluation runner for Member 1 (M1-M5).

Runs the real M1->M5 pipeline against cyber-patrol/data/fixtures/ using real
local Ollama (llama3.2:3b) and writes honest JSON metrics to
cyber-patrol/data/evidence/eval_results/level2_ollama.json.

Optional Groq dev-only debug run (--backend groq) writes strictly to
level2_groq.json and NEVER mixes Groq and Ollama metrics.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import psutil

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.ai.classifier import classify_fraud_detailed
from backend.ai.cloaking import compare_captures
from backend.ai.extractor import extract_from_row, extract_indicators_detailed
from backend.ai.feedback import retrieve_few_shot, seed_from_json
from backend.ai.llm_client import LLMClient
from backend.ai.ocr import compute_cer, extract_text_from_image
from backend.ai.qr_decoder import decode_qr_detailed
from contracts.schemas import CaptureSnapshot

FIXTURES_DIR = REPO_ROOT / "data" / "fixtures"
EVAL_DIR = REPO_ROOT / "data" / "evidence" / "eval_results"
TAXONOMY_PATH = REPO_ROOT / "contracts" / "fraud_taxonomy.json"


def _p95(values: List[float]) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = max(0, min(len(s) - 1, math.ceil(0.95 * len(s)) - 1))
    return round(s[idx], 2)


def _latency_summary(samples_ms: List[float]) -> Dict[str, Any]:
    if not samples_ms:
        return {"count": 0, "mean_ms": 0.0, "p95_ms": 0.0, "total_ms": 0.0, "samples_ms": []}
    total = sum(samples_ms)
    return {
        "count": len(samples_ms),
        "mean_ms": round(total / len(samples_ms), 2),
        "p95_ms": _p95(samples_ms),
        "total_ms": round(total, 2),
        "samples_ms": [round(x, 2) for x in samples_ms],
    }


def _norm_val(ind_type: str, val: str) -> str:
    v = (val or "").strip()
    if ind_type in {"domain", "email", "upi_id", "telegram", "social_handle"}:
        v = v.lower()
    if ind_type == "url":
        v = v.lower().rstrip("/")
    if ind_type == "whatsapp":
        v = v.lower().replace("https://", "").replace("http://", "").rstrip("/")
        if v.startswith("wa.me/"):
            return v
        digits = "".join(ch for ch in v if ch.isdigit())
        if digits:
            return "+" + digits if v.startswith("+") else digits
    if ind_type == "phone":
        digits = "".join(ch for ch in v if ch.isdigit())
        return ("+" + digits) if v.startswith("+") else digits
    return v


def _prf(tp: int, fp: int, fn: int) -> Dict[str, Any]:
    p = tp / (tp + fp) if (tp + fp) else 0.0
    r = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * p * r / (p + r)) if (p + r) else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(p, 4),
        "recall": round(r, 4),
        "f1": round(f1, 4),
    }


def _run_ocr_eval() -> Dict[str, Any]:
    ocr_gt = json.loads((FIXTURES_DIR / "ocr_ground_truth.json").read_text(encoding="utf-8"))
    sample_name = "ocr_sample_eng_tam.png"
    sample_path = FIXTURES_DIR / sample_name
    ref_text = ocr_gt[sample_name]
    t0 = time.perf_counter()
    try:
        out = extract_text_from_image(str(sample_path))
        hyp = out.text or ""
        meta = {
            "ok": out.ok,
            "engine": out.engine,
            "languages_used": out.languages_used,
            "tessdata_dir": out.tessdata_dir,
            "degraded": out.degraded,
            "degradation_reason": out.degradation_reason,
            "warnings": out.warnings,
            "confidence": out.confidence,
            "error": out.error,
        }
        cer = compute_cer(ref_text, hyp)
        latency_ms = (time.perf_counter() - t0) * 1000.0
        return {
            "sample": sample_name,
            "reference": ref_text,
            "hypothesis": hyp,
            "cer": round(cer, 4),
            "latency_ms": round(latency_ms, 2),
            "meta": meta,
            "error": out.error,
        }
    except Exception as exc:
        return {
            "sample": sample_name,
            "reference": ref_text,
            "hypothesis": "",
            "cer": None,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "meta": {},
            "error": f"{type(exc).__name__}: {exc}",
        }


def run_evaluation(
    *,
    backend: str,
    model: Optional[str] = None,
    ollama_url: Optional[str] = None,
    output_path: Path,
    cache_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    if cache_dir is None:
        cache_dir = EVAL_DIR / f"cache_{backend}"
    cache_dir.mkdir(parents=True, exist_ok=True)

    proc = psutil.Process(os.getpid())
    rss_start_mb = proc.memory_info().rss / (1024 * 1024)
    tracemalloc.start()

    if backend == "offline":
        os.environ["OLLAMA_URL"] = "http://127.0.0.1:19999"
        client_kwargs = {
            "backend": "ollama",
            "model": model or "llama3.2:3b",
            "cache_dir": str(cache_dir),
            "timeout": 1.0,
            "max_retries": 0,
            "offline_replay": True,
        }
        client = LLMClient(**client_kwargs)
        available = False
    else:
        client_kwargs = {
            "backend": backend,
            "cache_dir": str(cache_dir),
            "timeout": 90.0,
        }
        if model:
            client_kwargs["model"] = model
        if ollama_url:
            os.environ["OLLAMA_URL"] = ollama_url
        client = LLMClient(**client_kwargs)
        available = client.is_available()

    ncrp_gt = json.loads((FIXTURES_DIR / "ncrp_ground_truth.json").read_text(encoding="utf-8"))
    taxonomy = json.loads(TAXONOMY_PATH.read_text(encoding="utf-8"))
    all_qids = [q["id"] for q in taxonomy["taxonomy_questions"]]

    with (FIXTURES_DIR / "ncrp_synthetic.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    # --- M1 + M2 ---
    m1_latencies: List[float] = []
    m2_latencies: List[float] = []
    per_type_counts: Dict[str, Dict[str, int]] = {}
    m1_cases: List[Dict[str, Any]] = []
    m1_degraded_count = 0
    m1_llm_used_count = 0
    m1_llm_added_count = 0
    m1_rejected_count = 0

    m2_cases: List[Dict[str, Any]] = []
    m2_exact_fraud_type = 0
    m2_exact_website_type = 0
    m2_degraded_count = 0
    m2_llm_used_count = 0
    tax_tp = tax_fp = tax_tn = tax_fn = 0

    for row in rows:
        cid = row["complaint_id"]
        gt = ncrp_gt[cid]

        t0 = time.perf_counter()
        ext = extract_from_row(row, use_llm=(backend != "offline"), llm_client=client)
        m1_ms = (time.perf_counter() - t0) * 1000.0
        m1_latencies.append(m1_ms)
        if ext.degraded:
            m1_degraded_count += 1
        if ext.llm_used:
            m1_llm_used_count += 1
        llm_added = sum(1 for ind in ext.indicators if ind.method.value == "llm")
        m1_llm_added_count += llm_added
        m1_rejected_count += len(ext.rejected_llm_candidates)

        pred_by_type: Dict[str, set] = {}
        for ind in ext.indicators:
            tname = ind.type.value
            pred_by_type.setdefault(tname, set()).add(_norm_val(tname, ind.value))

        exp_by_type: Dict[str, set] = {}
        for tname, vals in gt.get("expected_indicators", {}).items():
            exp_by_type[tname] = {_norm_val(tname, v) for v in vals}

        all_types = set(pred_by_type) | set(exp_by_type)
        case_diff: Dict[str, Any] = {}
        for tname in sorted(all_types):
            p_set = pred_by_type.get(tname, set())
            e_set = exp_by_type.get(tname, set())
            tp = len(p_set & e_set)
            fp = len(p_set - e_set)
            fn = len(e_set - p_set)
            bucket = per_type_counts.setdefault(tname, {"tp": 0, "fp": 0, "fn": 0})
            bucket["tp"] += tp
            bucket["fp"] += fp
            bucket["fn"] += fn
            if fp or fn:
                case_diff[tname] = {"missing": sorted(e_set - p_set), "extra": sorted(p_set - e_set)}

        m1_cases.append(
            {
                "complaint_id": cid,
                "latency_ms": round(m1_ms, 2),
                "llm_used": ext.llm_used,
                "llm_model": ext.llm_model,
                "llm_added_candidates": llm_added,
                "degraded": ext.degraded,
                "degradation_reason": ext.degradation_reason,
                "rejected_llm_candidates": len(ext.rejected_llm_candidates),
                "diff": case_diff,
            }
        )

        # M2 classification on M1 output
        t1 = time.perf_counter()
        cls = classify_fraud_detailed(row.get("narrative", ""), ext.indicators, llm_client=client)
        m2_ms = (time.perf_counter() - t1) * 1000.0
        m2_latencies.append(m2_ms)
        if cls.degraded:
            m2_degraded_count += 1
        if cls.llm_used:
            m2_llm_used_count += 1

        ft_match = cls.fraud_type == gt["fraud_type"]
        wt_match = cls.website_type == gt["website_type"]
        if ft_match:
            m2_exact_fraud_type += 1
        if wt_match:
            m2_exact_website_type += 1

        gt_yes = set(gt.get("taxonomy_yes", []))
        pred_map = {a.question_id: bool(a.answer) for a in cls.taxonomy_answers}
        for qid in all_qids:
            p_ans = pred_map.get(qid, False)
            g_ans = qid in gt_yes
            if p_ans and g_ans:
                tax_tp += 1
            elif p_ans and not g_ans:
                tax_fp += 1
            elif not p_ans and g_ans:
                tax_fn += 1
            else:
                tax_tn += 1

        m2_cases.append(
            {
                "complaint_id": cid,
                "latency_ms": round(m2_ms, 2),
                "expected_fraud_type": gt["fraud_type"],
                "predicted_fraud_type": cls.fraud_type,
                "fraud_type_match": ft_match,
                "expected_website_type": gt["website_type"],
                "predicted_website_type": cls.website_type,
                "website_type_match": wt_match,
                "claimed_brand": cls.claimed_brand,
                "brand_domain_match": cls.brand_domain_match,
                "confidence": round(cls.confidence, 4),
                "fallback_triggered": cls.fallback_triggered,
                "fallback_reason": cls.fallback_reason,
                "llm_used": cls.llm_used,
                "llm_model": cls.llm_model,
                "degraded": cls.degraded,
                "degradation_reason": cls.degradation_reason,
                "predicted_taxonomy_yes": sorted([k for k, v in pred_map.items() if v]),
                "expected_taxonomy_yes": sorted(gt_yes),
            }
        )

    tot_tp = sum(b["tp"] for b in per_type_counts.values())
    tot_fp = sum(b["fp"] for b in per_type_counts.values())
    tot_fn = sum(b["fn"] for b in per_type_counts.values())
    m1_per_type = {t: _prf(b["tp"], b["fp"], b["fn"]) for t, b in sorted(per_type_counts.items())}
    ocr_eval = _run_ocr_eval()

    syn_0010 = next((c for c in m2_cases if c["complaint_id"] == "SYN-2026-0010"), None)
    tax_total = tax_tp + tax_fp + tax_tn + tax_fn
    tax_prf = _prf(tax_tp, tax_fp, tax_fn)

    # --- M3 QR ---
    qr_gt = json.loads((FIXTURES_DIR / "qr_ground_truth.json").read_text(encoding="utf-8"))
    qr_dir = FIXTURES_DIR / "qr"
    m3_latencies: List[float] = []
    qr_decoded_ok = qr_parse_ok = qr_verdict_ok = 0
    qr_llm_escalated = 0
    qr_borderline_count = 0
    m3_cases: List[Dict[str, Any]] = []
    for fname, gt in qr_gt.items():
        t0 = time.perf_counter()
        res = decode_qr_detailed(str(qr_dir / fname), claimed_brand=gt["claimed_brand"], use_llm=True, llm_client=client)
        ms = (time.perf_counter() - t0) * 1000.0
        m3_latencies.append(ms)
        dec_ok = res.decoded and (res.raw_payload == gt["raw_payload"])
        parse_ok = (res.is_upi is gt["is_upi"]) and (res.pa == gt["pa"]) and (res.pn == gt["pn"]) and (res.am == gt["am"])
        verd_ok = res.mismatch is gt["expected_mismatch"]
        if dec_ok:
            qr_decoded_ok += 1
        if parse_ok:
            qr_parse_ok += 1
        if verd_ok:
            qr_verdict_ok += 1
        if res.llm_used:
            qr_llm_escalated += 1
        if res.verdict == "borderline":
            qr_borderline_count += 1
        m3_cases.append(
            {
                "file": fname,
                "latency_ms": round(ms, 2),
                "decoded": res.decoded,
                "decode_ok": dec_ok,
                "parse_ok": parse_ok,
                "verdict_ok": verd_ok,
                "decode_method": res.decode_method,
                "attempts_count": len(res.attempts),
                "fuzzy_score": res.fuzzy_score,
                "mismatch": res.mismatch,
                "expected_mismatch": gt["expected_mismatch"],
                "verdict": res.verdict,
                "llm_used": res.llm_used,
                "degraded": res.degraded,
                "degradation_reason": res.degradation_reason,
            }
        )

    # --- M4 Cloaking ---
    snap_dir = FIXTURES_DIR / "snapshots"
    m4_latencies: List[float] = []
    m4_pairs = [("cloaked", True), ("benign_responsive", False)]
    m4_tp = m4_fp = m4_tn = m4_fn = 0
    m4_cases: List[Dict[str, Any]] = []
    for prefix, expected in m4_pairs:
        d_raw = json.loads((snap_dir / f"{prefix}_desktop.json").read_text(encoding="utf-8"))
        m_raw = json.loads((snap_dir / f"{prefix}_mobile.json").read_text(encoding="utf-8"))
        if d_raw.get("screenshot_path"):
            d_raw["screenshot_path"] = str(REPO_ROOT / d_raw["screenshot_path"])
        if m_raw.get("screenshot_path"):
            m_raw["screenshot_path"] = str(REPO_ROOT / m_raw["screenshot_path"])
        t0 = time.perf_counter()
        c_res = compare_captures(CaptureSnapshot(**d_raw), CaptureSnapshot(**m_raw))
        ms = (time.perf_counter() - t0) * 1000.0
        m4_latencies.append(ms)
        pred = c_res.cloaking_detected
        if pred and expected:
            m4_tp += 1
        elif pred and not expected:
            m4_fp += 1
        elif not pred and expected:
            m4_fn += 1
        else:
            m4_tn += 1
        m4_cases.append(
            {
                "pair": prefix,
                "latency_ms": round(ms, 2),
                "expected": expected,
                "predicted": pred,
                "score": round(c_res.score, 4),
                "triggered_rules": c_res.triggered_rules,
                "phash_distance": c_res.features.screenshot_phash_distance,
                "form_diff_score": round(c_res.features.form_diff_score, 4),
                "payment_diff_score": round(c_res.features.payment_diff_score, 4),
                "final_domain_differs": c_res.features.final_domain_differs,
                "degraded": c_res.degraded,
            }
        )

    # --- M5 Feedback retrieval ---
    m5_latencies: List[float] = []
    fb_store = EVAL_DIR / "eval_feedback_store.json"
    if fb_store.exists():
        fb_store.unlink()
    seed_from_json(str(FIXTURES_DIR / "feedback_seed.json"), store_path=str(fb_store))
    m5_queries = [
        {"name": "upi_demokyc", "kwargs": {"upi_ids": ["demokyc@okexample"]}, "expected_id": "FB-001"},
        {"name": "upi_ebbill", "kwargs": {"upi_ids": ["ebbillhelp@ybl"]}, "expected_id": "FB-003"},
        {"name": "brand_demobank", "kwargs": {"claimed_brand": "DemoBank"}, "expected_id": "FB-001"},
        {"name": "brand_tneb", "kwargs": {"claimed_brand": "TNEB"}, "expected_id": "FB-003"},
        {"name": "domain_library", "kwargs": {"domains": ["library.example"]}, "expected_id": "FB-002"},
        {"name": "favicon_library", "kwargs": {"favicon_hash": "-987654321"}, "expected_id": "FB-002"},
    ]
    hit1 = hit3 = 0
    m5_cases: List[Dict[str, Any]] = []
    for q in m5_queries:
        t0 = time.perf_counter()
        hits = retrieve_few_shot(store_path=str(fb_store), k=3, **q["kwargs"])
        ms = (time.perf_counter() - t0) * 1000.0
        m5_latencies.append(ms)
        ids = [h["example_id"] for h in hits]
        is_h1 = bool(ids) and ids[0] == q["expected_id"]
        is_h3 = q["expected_id"] in ids
        if is_h1:
            hit1 += 1
        if is_h3:
            hit3 += 1
        m5_cases.append({"query": q["name"], "latency_ms": round(ms, 2), "expected_id": q["expected_id"], "returned_ids": ids, "hit_at_1": is_h1, "hit_at_3": is_h3})

    # --- Offline replay mode & Dead Ollama port degradation tests ---
    with tempfile.TemporaryDirectory() as tmpdir:
        replay_cache = Path(tmpdir) / "replay_cache"
        replay_schema = {"type": "object", "properties": {"ping": {"type": "string"}}, "required": ["ping"], "additionalProperties": False}
        # Test offline replay mode using a pre-seeded synthetic cache entry (never touches network)
        old_ollama_url = os.environ.get("OLLAMA_URL")
        os.environ["OLLAMA_URL"] = "http://127.0.0.1:19999"
        try:
            replay_client = LLMClient(
                backend="ollama",
                model=client.model,
                cache_dir=str(replay_cache),
                timeout=1.0,
                max_retries=0,
                offline_replay=True,
            )
            prompt_cached = 'Return {"ping":"ok"}'
            cache_key = None
            if hasattr(replay_client, "_cache_key"):
                cache_key = replay_client._cache_key(prompt_cached, replay_schema, "", 0.0)
            if cache_key is not None and hasattr(replay_client, "_write_cache"):
                replay_client._write_cache(
                    cache_key,
                    data={"ping": "ok"},
                    raw_text='{"ping":"ok"}',
                    schema_name="structured_output",
                )
                hit_resp = replay_client.generate_json(prompt_cached, replay_schema)
            else:
                from backend.ai import llm_client as llm_mod

                ck = llm_mod._compute_cache_key(
                    backend="ollama",
                    model=client.model,
                    system_prompt="",
                    prompt=prompt_cached,
                    json_schema=replay_schema,
                    temperature=0.0,
                )
                replay_client._write_cache(
                    ck,
                    data={"ping": "ok"},
                    raw_text='{"ping":"ok"}',
                    schema_name="structured_output",
                )
                hit_resp = replay_client.generate_json(prompt_cached, replay_schema)
            miss_resp = replay_client.generate_json('Return {"ping":"uncached"}', replay_schema)
            replay_hit_result = {
                "mode": "synthetic_cache_entry_with_dead_ollama_port",
                "cached_hit_ok": hit_resp.ok,
                "cached_hit_flag": hit_resp.cache_hit,
                "cached_data": hit_resp.data,
                "uncached_unreachable_ok": miss_resp.ok,
                "uncached_unreachable_degraded": miss_resp.degraded,
                "uncached_unreachable_reason": miss_resp.degradation_reason,
            }
        finally:
            if old_ollama_url is None:
                os.environ.pop("OLLAMA_URL", None)
            else:
                os.environ["OLLAMA_URL"] = old_ollama_url

        # Dead Ollama port end-to-end degradation check (M1 + M2)
        dead_cache = Path(tmpdir) / "dead_cache"
        old_ollama_url = os.environ.get("OLLAMA_URL")
        os.environ["OLLAMA_URL"] = "http://127.0.0.1:19999"
        try:
            dead_client = LLMClient(backend="ollama", model="llama3.2:3b", cache_dir=str(dead_cache), timeout=1.5, max_retries=0)
            dead_m1 = extract_indicators_detailed(rows[0]["narrative"], use_llm=True, llm_client=dead_client)
            dead_m2 = classify_fraud_detailed(rows[0]["narrative"], dead_m1.indicators, llm_client=dead_client)
            dead_port_test = {
                "dead_url": "http://127.0.0.1:19999",
                "m1_no_crash": True,
                "m1_degraded": dead_m1.degraded,
                "m1_degradation_reason": dead_m1.degradation_reason,
                "m1_regex_indicator_count": len(dead_m1.indicators),
                "m2_no_crash": True,
                "m2_degraded": dead_m2.degraded,
                "m2_degradation_reason": dead_m2.degradation_reason,
                "m2_fraud_type": dead_m2.fraud_type,
            }
        finally:
            if old_ollama_url is None:
                os.environ.pop("OLLAMA_URL", None)
            else:
                os.environ["OLLAMA_URL"] = old_ollama_url

    _, traced_peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    rss_end_mb = proc.memory_info().rss / (1024 * 1024)

    groq_key_present = bool(os.getenv("GROQ_API_KEY"))

    report: Dict[str, Any] = {
        "backend": backend,
        "label": (
            "dev-only, cloud, not a performance claim"
            if backend == "groq"
            else ("local offline degraded heuristic" if backend == "offline" else "local Ollama")
        ),
        "model": client.model,
        "cloud_dev_only": client.cloud_dev_only,
        "llm_available": available,
        "rate_limit_429_hits": getattr(client, "total_429_hits", 0),
        "total_llm_attempts": getattr(client, "total_attempts", 0),
        "ollama_live": "not_run_user_skipped_unconfigured" if backend == "offline" else ("executed" if backend == "ollama" and available else "not_applicable"),
        "groq_api_key_present": groq_key_present,
        "groq_debug": "not_run_user_skipped_unconfigured" if backend != "groq" else "executed",
        "memory": {
            "rss_start_mb": round(rss_start_mb, 2),
            "rss_end_mb": round(rss_end_mb, 2),
            "tracemalloc_peak_mb": round(traced_peak / (1024 * 1024), 2),
        },
        "latency": {
            "m1_extraction": _latency_summary(m1_latencies),
            "m2_classification": _latency_summary(m2_latencies),
            "m3_qr": _latency_summary(m3_latencies),
            "m4_cloaking": _latency_summary(m4_latencies),
            "m5_feedback": _latency_summary(m5_latencies),
        },
        "m1_extraction": {
            "overall_micro": _prf(tot_tp, tot_fp, tot_fn),
            "per_type": m1_per_type,
            "llm_used_cases": m1_llm_used_count,
            "llm_added_candidates": m1_llm_added_count,
            "degraded_cases": m1_degraded_count,
            "total_rejected_llm_candidates": m1_rejected_count,
            "ocr_eval": ocr_eval,
            "cases": m1_cases,
        },
        "m2_classification": {
            "total_cases": len(rows),
            "fraud_type_exact_matches": m2_exact_fraud_type,
            "fraud_type_exact_agreement": round(m2_exact_fraud_type / len(rows), 4),
            "website_type_exact_matches": m2_exact_website_type,
            "website_type_exact_agreement": round(m2_exact_website_type / len(rows), 4),
            "taxonomy_yes_no": {
                **tax_prf,
                "tn": tax_tn,
                "accuracy": round((tax_tp + tax_tn) / tax_total, 4) if tax_total else 0.0,
            },
            "syn_2026_0010_fallback_check": {
                "passed": bool(syn_0010 and syn_0010["predicted_fraud_type"] == "Suspicious - category undetermined" and syn_0010["fallback_triggered"]),
                "case": syn_0010,
            },
            "llm_used_cases": m2_llm_used_count,
            "degraded_cases": m2_degraded_count,
            "cases": m2_cases,
        },
        "m3_qr": {
            "total": len(qr_gt),
            "decode_success_rate": round(qr_decoded_ok / len(qr_gt), 4),
            "upi_parse_accuracy": round(qr_parse_ok / len(qr_gt), 4),
            "mismatch_verdict_accuracy": round(qr_verdict_ok / len(qr_gt), 4),
            "llm_escalated_cases": qr_llm_escalated,
            "borderline_cases": qr_borderline_count,
            "cases": m3_cases,
        },
        "m4_cloaking": {
            "tp": m4_tp,
            "fp": m4_fp,
            "tn": m4_tn,
            "fn": m4_fn,
            "cases": m4_cases,
        },
        "m5_feedback": {
            "total_queries": len(m5_queries),
            "hit_at_1_rate": round(hit1 / len(m5_queries), 4),
            "hit_at_3_rate": round(hit3 / len(m5_queries), 4),
            "cases": m5_cases,
        },
        "offline_replay_mode_test": replay_hit_result,
        "ollama_dead_port_test": dead_port_test,
    }

    output_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", choices=["offline", "ollama", "groq"], default="offline")
    parser.add_argument("--model", default=None)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()

    if args.backend == "groq":
        if not os.getenv("GROQ_API_KEY"):
            print("GROQ_API_KEY not set — skipping groq debug run (not_run_no_api_key).")
            return
        os.environ["DEV_ALLOW_CLOUD_LLM"] = "1"
        os.environ["OFFLINE_REPLAY_MODE"] = "false"
        out = Path(args.output) if args.output else (EVAL_DIR / "level2_groq.json")
    elif args.backend == "offline":
        out = Path(args.output) if args.output else (EVAL_DIR / "level2_offline.json")
    else:
        out = Path(args.output) if args.output else (EVAL_DIR / "level2_ollama.json")

    report = run_evaluation(backend=args.backend, model=args.model, output_path=out)
    print(f"Saved Level 2 report to {out}")
    print(
        json.dumps(
            {
                "backend": report["backend"],
                "model": report["model"],
                "llm_available": report["llm_available"],
                "m1_micro_f1": report["m1_extraction"]["overall_micro"]["f1"],
                "m1_ocr_cer": report["m1_extraction"]["ocr_eval"]["cer"],
                "m2_fraud_type_agreement": report["m2_classification"]["fraud_type_exact_agreement"],
                "m2_taxonomy_accuracy": report["m2_classification"]["taxonomy_yes_no"]["accuracy"],
                "m2_0010_fallback_passed": report["m2_classification"]["syn_2026_0010_fallback_check"]["passed"],
                "m3_decode_rate": report["m3_qr"]["decode_success_rate"],
                "m3_verdict_accuracy": report["m3_qr"]["mismatch_verdict_accuracy"],
                "m4_confusion": {k: report["m4_cloaking"][k] for k in ("tp", "fp", "tn", "fn")},
                "m5_hit_at_1": report["m5_feedback"]["hit_at_1_rate"],
                "dead_port_m1_degraded": report["ollama_dead_port_test"]["m1_degraded"],
                "dead_port_m2_degraded": report["ollama_dead_port_test"]["m2_degraded"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
