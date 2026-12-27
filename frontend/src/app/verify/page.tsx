"use client";

import { useEffect, useState } from "react";
import {
  fetchInvestigation,
  fetchInvestigations,
  submitVerification,
  type InvestigationDetail,
  type InvestigationSummary,
  type VerificationStatus,
} from "@/lib/api";
import { NoticeModal } from "@/components/NoticeModal";
import { RiskGauge } from "@/components/RiskGauge";
import { VerifyBadge } from "@/components/VerifyBadge";

export default function VerifyPage() {
  const [items, setItems] = useState<InvestigationSummary[]>([]);
  const [selected, setSelected] = useState<InvestigationDetail | null>(null);
  const [notes, setNotes] = useState("");
  const [loading, setLoading] = useState(true);
  const [actionBusy, setActionBusy] = useState(false);
  const [noticeOpen, setNoticeOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  async function loadList() {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchInvestigations(100);
      setItems(data.investigations);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load verification queue.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadList();
  }, []);

  async function handleSelect(complaintId: string) {
    setError(null);
    setMessage(null);
    setNoticeOpen(false);
    try {
      const detail = await fetchInvestigation(complaintId);
      setSelected(detail);
      setNotes(detail.analyst_notes || "");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load investigation.");
    }
  }

  async function handleDecision(status: VerificationStatus) {
    if (!selected) return;
    setActionBusy(true);
    setError(null);
    setMessage(null);
    try {
      await submitVerification({
        target_id: selected.complaint_id,
        status,
        analyst_notes: notes,
      });
      const updated = await fetchInvestigation(selected.complaint_id);
      setSelected(updated);
      setMessage(`Updated ${selected.complaint_id} to ${status}.`);
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit verdict.");
    } finally {
      setActionBusy(false);
    }
  }

  return (
    <main className="p-8 max-w-6xl mx-auto space-y-6">
      <div>
        <h1 className="text-2xl font-bold mb-1">Analyst Verification Queue</h1>
        <p className="text-slate-400 text-sm">
          Review flagged complaints, inspect indicators, and record human officer verdicts. Draft notices
          require &quot;verified_fraud&quot; status.
        </p>
      </div>

      {error && (
        <div className="rounded-lg border border-red-800 bg-red-950/50 p-3 text-sm text-red-300">
          {error}
        </div>
      )}
      {message && (
        <div className="rounded-lg border border-emerald-800 bg-emerald-950/50 p-3 text-sm text-emerald-300">
          {message}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <section className="rounded-lg border border-slate-800 bg-slate-900 p-4 space-y-2 lg:col-span-1">
          <h2 className="text-sm font-semibold text-slate-200 mb-2">
            Investigations ({items.length})
          </h2>
          {loading ? (
            <p className="text-xs text-slate-400">Loading queue...</p>
          ) : items.length === 0 ? (
            <p className="text-xs text-slate-400">No complaints submitted yet.</p>
          ) : (
            <ul className="space-y-2 max-h-[32rem] overflow-y-auto pr-1">
              {items.map((item) => (
                <li key={item.complaint_id}>
                  <button
                    type="button"
                    onClick={() => handleSelect(item.complaint_id)}
                    className={`w-full text-left rounded border p-3 transition-colors ${
                      selected?.complaint_id === item.complaint_id
                        ? "border-blue-500 bg-slate-800"
                        : "border-slate-800 bg-slate-950 hover:border-slate-700"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-xs font-medium">{item.complaint_id}</span>
                      <span className="text-xs text-slate-400">{item.overall_risk.toFixed(0)}%</span>
                    </div>
                    <div className="text-xs text-slate-400 mt-1">{item.fraud_type}</div>
                    <div className="mt-2">
                      <VerifyBadge status={item.status} />
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="rounded-lg border border-slate-800 bg-slate-900 p-5 lg:col-span-2">
          {!selected ? (
            <p className="text-sm text-slate-400">
              Select an investigation from the list to inspect evidence and record a decision.
            </p>
          ) : (
            <div className="space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-lg font-semibold font-mono">{selected.complaint_id}</h2>
                  <p className="text-xs text-slate-400">
                    Source: {selected.source} · Reported: {selected.reported_at}
                  </p>
                </div>
                <VerifyBadge status={selected.status} />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <RiskGauge score={selected.risk.overall_risk} label="Overall Risk" />
                <RiskGauge score={selected.risk.payment_risk} label="Payment Risk" />
              </div>

              <div className="rounded border border-slate-800 bg-slate-950 p-4 text-sm space-y-2">
                <div className="text-xs uppercase text-slate-400">Narrative</div>
                <p className="text-slate-200 whitespace-pre-wrap">{selected.narrative}</p>
                <div className="text-xs text-slate-400 pt-2 border-t border-slate-800">
                  {selected.classification.explanation}
                </div>
                <div className="text-xs text-slate-300">
                  Red Flags: {selected.red_flags.length ? selected.red_flags.join(", ") : "None"}
                </div>
              </div>

              <div>
                <h3 className="text-sm font-semibold mb-2">
                  Indicators ({selected.indicators.length})
                </h3>
                {selected.indicators.length === 0 ? (
                  <p className="text-xs text-slate-400">No indicators stored.</p>
                ) : (
                  <ul className="space-y-1 text-xs">
                    {selected.indicators.map((ind, idx) => (
                      <li
                        key={`${ind.type}-${ind.value}-${idx}`}
                        className="rounded border border-slate-800 bg-slate-950 px-3 py-2 flex flex-wrap justify-between gap-2"
                      >
                        <span>
                          <span className="font-mono text-blue-300 mr-2">{ind.type}</span>
                          <span className="break-all">{ind.value}</span>
                        </span>
                        <span className="text-slate-400">
                          {ind.source} ({ind.confidence})
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="space-y-3 pt-3 border-t border-slate-800">
                <label className="block text-xs text-slate-400">Officer Notes</label>
                <textarea
                  rows={2}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Record verification rationale..."
                  className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
                />
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={actionBusy}
                    onClick={() => handleDecision("verified_fraud")}
                    className="rounded bg-red-700 hover:bg-red-600 disabled:opacity-50 px-3 py-2 text-xs font-medium text-white"
                  >
                    Approve (Verified Fraud)
                  </button>
                  <button
                    type="button"
                    disabled={actionBusy}
                    onClick={() => handleDecision("false_positive")}
                    className="rounded bg-emerald-700 hover:bg-emerald-600 disabled:opacity-50 px-3 py-2 text-xs font-medium text-white"
                  >
                    Reject (False Positive)
                  </button>
                  <button
                    type="button"
                    disabled={actionBusy}
                    onClick={() => handleDecision("needs_review")}
                    className="rounded bg-sky-700 hover:bg-sky-600 disabled:opacity-50 px-3 py-2 text-xs font-medium text-white"
                  >
                    Needs Further Review
                  </button>
                  <button
                    type="button"
                    disabled={selected.status !== "verified_fraud"}
                    onClick={() => setNoticeOpen((v) => !v)}
                    className="rounded border border-amber-700 bg-amber-950/60 hover:bg-amber-900 disabled:opacity-40 disabled:cursor-not-allowed px-3 py-2 text-xs font-medium text-amber-200"
                  >
                    Draft Notice
                  </button>
                </div>
                {selected.status !== "verified_fraud" && (
                  <p className="text-xs text-slate-500">
                    Draft Section 79(3)(b) notice generation unlocks after officer approval (&quot;verified_fraud&quot;).
                  </p>
                )}
              </div>

              <NoticeModal
                targetId={selected.complaint_id}
                open={noticeOpen}
                onClose={() => setNoticeOpen(false)}
              />
            </div>
          )}
        </section>
      </div>
    </main>
  );
}
