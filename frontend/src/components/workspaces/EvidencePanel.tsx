"use client";

import React, { useMemo, useState } from "react";
import { Database, Info, Search, Eye, X, Download } from "lucide-react";
import { useTraceGrid } from "@/lib/store";
import { getTranslation } from "@/lib/i18n";
import { PageHeader } from "@/components/PageHeader";
import { DataOriginBadge, StatusBadge } from "@/components/StatusBadge";
import { CopyButton } from "@/components/CopyButton";

interface EvidenceItem {
  id: string;
  complaintId: string;
  relatedDomain: string;
  fullUrl: string;
  evidenceType: "Complaint Narrative Record" | "URL Reference" | "Draft Notice Record";
  captureTime: string;
  content: string;
  aiNote: string;
  hashValue: string | null;
  isDemo: boolean;
}

export function EvidencePanel() {
  const { lang, complaints, notices, demoModeActive, loadDemoDataset, loadingDemo } = useTraceGrid();
  const t = getTranslation(lang);

  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<EvidenceItem | null>(null);

  const items = useMemo<EvidenceItem[]>(() => {
    const rows: EvidenceItem[] = [];

    for (const c of complaints) {
      const urlInd = c.indicators.find((i) => i.type === "url");
      let dom = "—";
      if (urlInd) {
        try {
          dom = new URL(urlInd.value).hostname;
        } catch {
          dom = urlInd.value;
        }
      }

      rows.push({
        id: `EV-${c.complaint.id}`,
        complaintId: c.complaint.id,
        relatedDomain: dom,
        fullUrl: urlInd?.value || "Not present",
        evidenceType: "Complaint Narrative Record",
        captureTime: c.processed_at,
        content: c.complaint.narrative,
        aiNote: `AI Lead (${c.classification.fraud_type.replaceAll("_", " ")}): ${c.classification.explanation}`,
        hashValue: null,
        isDemo: c.origin === "demo_synthetic",
      });
    }

    for (const n of notices) {
      rows.push({
        id: `EV-${n.notice_id}`,
        complaintId: n.target_id,
        relatedDomain: n.target_id,
        fullUrl: "—",
        evidenceType: "Draft Notice Record",
        captureTime: n.generated_at,
        content: `Draft ${n.section} notice generated at backend path: ${n.file_path}`,
        aiNote: "Generated under human authority via POST /api/notices/.",
        hashValue: n.evidence_hash || null,
        isDemo: false,
      });
    }

    return rows;
  }, [complaints, notices]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (i) =>
        i.id.toLowerCase().includes(q) ||
        i.complaintId.toLowerCase().includes(q) ||
        i.relatedDomain.toLowerCase().includes(q) ||
        i.content.toLowerCase().includes(q)
    );
  }, [items, search]);

  const handleExportJson = (item: EvidenceItem) => {
    const blob = new Blob([JSON.stringify(item, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${item.id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-4">

      <div className="mb-5 flex items-start gap-2.5 rounded-xl border border-status-info-border bg-status-info-bg px-4 py-2.5 text-xs text-status-info">
        <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        <span>
          Original complaint records and AI-generated leads are displayed separately. Because the
          current FastAPI backend does not expose a screenshot or manifest download endpoint,{" "}
          <strong>no synthetic SHA-256 hashes are fabricated</strong>. Hashes are shown only when
          supplied in a real draft notice record.
        </span>
      </div>

      <section className="tg-card overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-hairline px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-sm font-semibold text-navy">
              Preserved Evidence Records ({filtered.length})
            </h2>
            <p className="text-xs text-ink-secondary">
              Search by evidence ID, complaint ID, domain or content.
            </p>
          </div>
          <div className="relative w-full sm:w-72">
            <Search
              className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted"
              aria-hidden="true"
            />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search evidence vault..."
              aria-label="Search evidence"
              className="tg-input py-1.5 pl-8 text-xs"
            />
          </div>
        </div>

        {filtered.length === 0 ? (
          <div className="px-6 py-12 text-center">
            <Database className="mx-auto h-9 w-9 text-ink-muted" aria-hidden="true" />
            <p className="mt-2 text-sm font-medium text-ink">No evidence records in vault yet</p>
            <p className="mt-1 text-xs text-ink-secondary">
              Processed complaints and generated draft notices will appear here with timestamps.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full divide-y divide-hairline">
              <thead className="bg-slate-50">
                <tr>
                  <th className="tg-th">Evidence ID</th>
                  <th className="tg-th">Type</th>
                  <th className="tg-th">Source Complaint</th>
                  <th className="tg-th">Related Domain</th>
                  <th className="tg-th">Captured At</th>
                  <th className="tg-th">SHA-256 Hash</th>
                  <th className="tg-th text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline bg-surface">
                {filtered.map((item) => (
                  <tr key={item.id} className="hover:bg-slate-50">
                    <td className="tg-td font-mono text-xs font-medium text-navy">{item.id}</td>
                    <td className="tg-td whitespace-nowrap">
                      <StatusBadge label={item.evidenceType} tone="neutral" />
                    </td>
                    <td className="tg-td font-mono text-xs text-ink">{item.complaintId}</td>
                    <td className="tg-td font-mono text-xs text-brand">{item.relatedDomain}</td>
                    <td className="tg-td whitespace-nowrap text-xs text-ink-secondary">
                      {new Date(item.captureTime).toLocaleString("en-IN")}
                    </td>
                    <td className="tg-td text-xs">
                      {item.hashValue ? (
                        <div className="flex items-center gap-1.5">
                          <span className="max-w-[140px] truncate font-mono text-[11px] text-ink">
                            {item.hashValue}
                          </span>
                          <CopyButton text={item.hashValue} label="Copy" />
                        </div>
                      ) : (
                        <span className="text-[11px] text-ink-muted">Not provided by backend</span>
                      )}
                    </td>
                    <td className="tg-td whitespace-nowrap text-right">
                      <div className="inline-flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => setSelected(item)}
                          className="inline-flex items-center gap-1 rounded border border-hairline px-2 py-1 text-xs font-medium text-navy hover:bg-slate-50"
                        >
                          <Eye className="h-3 w-3" aria-hidden="true" />
                          View
                        </button>
                        <button
                          type="button"
                          onClick={() => handleExportJson(item)}
                          className="inline-flex items-center gap-1 rounded border border-hairline px-2 py-1 text-xs font-medium text-ink-secondary hover:bg-slate-50"
                          title="Export record metadata JSON"
                        >
                          <Download className="h-3 w-3" aria-hidden="true" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Evidence Detail Modal */}
      {selected && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-2xl rounded-xl border border-hairline bg-surface shadow-elevated">
            <div className="flex items-center justify-between border-b border-hairline px-6 py-4">
              <div>
                <h2 className="font-mono text-base font-semibold text-navy">{selected.id}</h2>
                <p className="text-xs text-ink-secondary">{selected.evidenceType}</p>
              </div>
              <button
                type="button"
                onClick={() => setSelected(null)}
                className="rounded p-1.5 text-ink-secondary hover:bg-slate-100"
                aria-label="Close evidence preview"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="space-y-4 p-6">
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-navy">
                  Original Source Record (Unmodified)
                </h3>
                <div className="mt-1.5 rounded-xl border border-hairline bg-canvas p-3 text-xs leading-relaxed text-ink">
                  {selected.content}
                </div>
              </div>

              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-status-info">
                  Separate AI / System Analysis Note
                </h3>
                <div className="mt-1.5 rounded-xl border border-status-info-border bg-status-info-bg p-3 text-xs text-status-info">
                  {selected.aiNote}
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
                <div className="rounded border border-hairline bg-canvas p-3">
                  <div className="text-ink-secondary">Full URL</div>
                  <div className="mt-0.5 break-all font-mono text-ink">{selected.fullUrl}</div>
                </div>
                <div className="rounded border border-hairline bg-canvas p-3">
                  <div className="text-ink-secondary">SHA-256 Hash</div>
                  <div className="mt-0.5 break-all font-mono text-ink">
                    {selected.hashValue || "Unavailable — not returned by backend"}
                  </div>
                </div>
              </div>

              <div className="flex justify-end gap-2 border-t border-hairline pt-4">
                <button
                  type="button"
                  onClick={() => handleExportJson(selected)}
                  className="tg-btn-secondary text-xs"
                >
                  <Download className="h-3.5 w-3.5" aria-hidden="true" />
                  Export JSON
                </button>
                <button
                  type="button"
                  onClick={() => setSelected(null)}
                  className="tg-btn-navy text-xs"
                >
                  Close
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
