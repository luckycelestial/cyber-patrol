"use client";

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
  );
}
