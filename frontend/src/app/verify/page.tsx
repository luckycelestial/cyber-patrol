"use client";

<<<<<<< HEAD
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
=======
import React, { Suspense, useEffect, useMemo, useState } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import { Database, ShieldCheck } from "lucide-react";
import { useTraceGrid } from "@/lib/store";
import type { VerificationStatus } from "@/lib/api";
import { PageHeader } from "@/components/PageHeader";
import { VerifyBadge } from "@/components/VerifyBadge";
import { ReviewPanel } from "@/components/ReviewPanel";
import { EvidencePanel } from "@/components/workspaces/EvidencePanel";

type MainTab = "review" | "evidence";

function VerifyInner() {
  const params = useSearchParams();
  const router = useRouter();
  const { complaints, demoModeActive, loadDemoDataset, loadingDemo } = useTraceGrid();

  const paramTab = params.get("tab") === "evidence" ? "evidence" : "review";
  const [activeTab, setActiveTab] = useState<MainTab>(paramTab);
  const [filter, setFilter] = useState<"all" | VerificationStatus>("all");
  const [selectedId, setSelectedId] = useState<string | null>(null);

  useEffect(() => {
    setActiveTab(paramTab);
  }, [paramTab]);

  const switchTab = (next: MainTab) => {
    setActiveTab(next);
    router.replace(next === "evidence" ? "/verify?tab=evidence" : "/verify", { scroll: false });
  };

  const filtered = useMemo(() => {
    if (filter === "all") return complaints;
    return complaints.filter((c) => c.verification_status === filter);
  }, [complaints, filter]);

  const selected = useMemo(
    () => filtered.find((c) => c.complaint.id === selectedId) || filtered[0] || null,
    [filtered, selectedId]
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="Review & Evidence"
        subtitle="Review AI-generated investigative leads, record analyst verdicts and inspect preserved evidence records."
        badge={
          demoModeActive ? (
            <span className="inline-flex items-center rounded-md border border-hairline bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-ink-secondary">
              Demo Dataset
            </span>
          ) : undefined
        }
        actions={
          complaints.length === 0 ? (
            <button
              type="button"
              onClick={() => loadDemoDataset()}
              disabled={loadingDemo}
              className="tg-btn-secondary"
            >
              <Database className="h-4 w-4" aria-hidden="true" />
              {loadingDemo ? "Loading..." : "Load Demo Dataset"}
            </button>
          ) : undefined
        }
      />

      {/* Consolidated Tab Bar */}
      <div className="flex gap-1 border-b border-hairline" role="tablist" aria-label="Review and evidence sections">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "review"}
          onClick={() => switchTab("review")}
          className={`inline-flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-medium transition-colors ${
            activeTab === "review"
              ? "border-brand text-brand"
              : "border-transparent text-ink-secondary hover:text-ink"
          }`}
        >
          <ShieldCheck className="h-4 w-4" aria-hidden="true" />
          Review Queue
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "evidence"}
          onClick={() => switchTab("evidence")}
          className={`inline-flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-medium transition-colors ${
            activeTab === "evidence"
              ? "border-brand text-brand"
              : "border-transparent text-ink-secondary hover:text-ink"
          }`}
        >
          <Database className="h-4 w-4" aria-hidden="true" />
          Evidence Records
        </button>
      </div>

      {activeTab === "evidence" ? (
        <EvidencePanel />
      ) : (
        <div className="space-y-5">
          {/* Status Filter Strip */}
          <div className="flex flex-wrap gap-2">
            {(
              [
                { key: "all", label: "All Items" },
                { key: "pending", label: "Pending Review" },
                { key: "needs_review", label: "Further Examination" },
                { key: "verified_fraud", label: "Confirmed" },
                { key: "false_positive", label: "Benign / False Positive" },
              ] as { key: "all" | VerificationStatus; label: string }[]
            ).map((tab) => {
              const active = filter === tab.key;
              const cnt =
                tab.key === "all"
                  ? complaints.length
                  : complaints.filter((c) => c.verification_status === tab.key).length;
              return (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => setFilter(tab.key)}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                    active
                      ? "border-navy bg-navy text-white"
                      : "border-hairline bg-surface text-ink-secondary hover:bg-slate-50"
                  }`}
                >
                  <span>{tab.label}</span>
                  <span
                    className={`rounded px-1.5 py-0.5 text-[11px] ${
                      active ? "bg-white/20 text-white" : "bg-slate-100 text-ink-secondary"
                    }`}
                  >
                    {cnt}
                  </span>
                </button>
              );
            })}
          </div>

          {filtered.length === 0 ? (
            <div className="tg-card px-6 py-14 text-center">
              <ShieldCheck className="mx-auto h-9 w-9 text-ink-muted" aria-hidden="true" />
              <p className="mt-3 text-sm font-medium text-ink">No findings in this review queue</p>
              <p className="mt-1 text-xs text-ink-secondary">
                Upload complaints or choose another status filter to review analyst findings.
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
              {/* Queue List */}
              <div className="tg-card overflow-hidden lg:col-span-2">
                <div className="border-b border-hairline px-5 py-3 text-xs font-semibold uppercase tracking-wide text-ink-secondary">
                  Findings ({filtered.length})
                </div>
                <ul className="max-h-[600px] divide-y divide-hairline overflow-y-auto">
                  {filtered.map((item) => {
                    const isSelected = selected?.complaint.id === item.complaint.id;
                    return (
                      <li key={item.complaint.id}>
                        <button
                          type="button"
                          onClick={() => setSelectedId(item.complaint.id)}
                          className={`w-full px-5 py-3.5 text-left transition-colors ${
                            isSelected ? "bg-brand-subtle" : "hover:bg-slate-50"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono text-xs font-semibold text-ink">
                              {item.complaint.id}
                            </span>
                            <VerifyBadge status={item.verification_status} />
                          </div>
                          <div className="mt-1 text-xs capitalize text-ink-secondary">
                            {item.classification.fraud_type.replaceAll("_", " ")} •{" "}
                            {item.indicators.length} indicator(s)
                          </div>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </div>

              {/* Detail & Verdict Panel */}
              <div className="space-y-5 lg:col-span-3">
                {selected && (
                  <>
                    <div className="tg-card p-6">
                      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline pb-3">
                        <h2 className="font-mono text-base font-semibold text-ink">
                          {selected.complaint.id}
                        </h2>
                        <span className="text-xs text-ink-secondary">
                          {selected.complaint.source}
                        </span>
                      </div>
                      <p className="mt-3 text-sm leading-relaxed text-ink">
                        {selected.complaint.narrative}
                      </p>
                      <div className="mt-4 flex flex-wrap gap-1.5">
                        {selected.indicators.map((ind, i) => (
                          <span
                            key={i}
                            className="rounded-lg border border-hairline bg-canvas px-2.5 py-1 font-mono text-xs text-ink"
                          >
                            {ind.type}: {ind.value}
                          </span>
                        ))}
                      </div>
                    </div>

                    <ReviewPanel
                      key={selected.complaint.id}
                      targetId={selected.complaint.id}
                      currentStatus={selected.verification_status}
                      initialNotes={selected.analyst_notes}
                      aiFinding={selected.classification.fraud_type.replaceAll("_", " ")}
                      aiReason={selected.classification.explanation}
                      sourceLabel={selected.complaint.source}
                    />
                  </>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default function VerifyPage() {
  return (
    <Suspense fallback={<div className="p-6 text-sm text-ink-secondary">Loading review workspace...</div>}>
      <VerifyInner />
    </Suspense>
>>>>>>> origin/ui-updates
  );
}
