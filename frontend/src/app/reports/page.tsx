"use client";

import React, { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  AlertCircle,
  CheckCircle2,
  Download,
  FileText,
  Info,
  Loader2,
} from "lucide-react";
import { createNotice } from "@/lib/api";
import { useTraceGrid } from "@/lib/store";
import { getTranslation } from "@/lib/i18n";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";

const REPORT_TYPES = [
  "Draft Section 79(3)(b) IT Act Notice (API)",
  "Individual Website Investigation Report (Export)",
  "Complaint Intelligence Report (Export)",
  "Payment Risk Report (Export)",
  "Consolidated Intelligence Report (Export)",
];

function ReportsInner() {
  const params = useSearchParams();
  const { lang, complaints, notices, addNoticeRecord } = useTraceGrid();
  const t = getTranslation(lang);

  const [reportType, setReportType] = useState(REPORT_TYPES[0]);
  const [targetId, setTargetId] = useState(params.get("target") || "");
  const [recipient, setRecipient] = useState("Nodal Officer / Intermediary Abuse Desk");
  const [evidenceHash, setEvidenceHash] = useState("");
  const [generating, setGenerating] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; message: string } | null>(null);

  useEffect(() => {
    const tgt = params.get("target");
    if (tgt) setTargetId(tgt);
  }, [params]);

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    setFeedback(null);

    if (reportType.includes("Section 79(3)(b)")) {
      if (!targetId.trim() || !recipient.trim()) {
        setFeedback({ type: "err", message: "Target ID / Domain and Recipient are required." });
        return;
      }
      setGenerating(true);
      try {
        const noticeId = `TG-79B-${Date.now().toString().slice(-6)}`;
        const providedHash = evidenceHash.trim() || "NOT-SUPPLIED-PENDING-BACKEND-HASH";
        const resp = await createNotice({
          notice_id: noticeId,
          target_id: targetId.trim(),
          section: "Section 79(3)(b) IT Act, 2000",
          recipient: recipient.trim(),
          evidence_hash: providedHash,
        });
        addNoticeRecord({
          notice_id: resp.notice_id,
          target_id: targetId.trim(),
          report_type: "Draft Section 79(3)(b) Notice",
          section: "Section 79(3)(b) IT Act, 2000",
          recipient: recipient.trim(),
          evidence_hash: providedHash,
          file_path: resp.file_path,
          generated_at: new Date().toISOString(),
          status: "Draft — Pending Human Approval",
        });
        setFeedback({
          type: "ok",
          message: `Draft notice ${resp.notice_id} written by backend to ${resp.file_path}. NOT officially issued — requires human approval.`,
        });
      } catch (err) {
        setFeedback({
          type: "err",
          message: err instanceof Error ? err.message : "Failed to create draft notice.",
        });
      } finally {
        setGenerating(false);
      }
      return;
    }

    // Client-side structured text/report export from current session records
    const lines = [
      "TRACEGRID — HACKATHON PROTOTYPE REPORT",
      `Report Type: ${reportType}`,
      `Target / Scope: ${targetId.trim() || "All session records"}`,
      `Generated At: ${new Date().toISOString()}`,
      "Status: DRAFT — Investigative lead summary only. Requires human verification.",
      "",
      `Processed Complaints in Session: ${complaints.length}`,
      "------------------------------------------------------------",
    ];
    const matching = targetId.trim()
      ? complaints.filter(
          (c) =>
            c.complaint.id.toLowerCase().includes(targetId.toLowerCase()) ||
            c.complaint.narrative.toLowerCase().includes(targetId.toLowerCase())
        )
      : complaints;

    if (matching.length === 0) {
      lines.push("No matching complaints found in current session.");
    } else {
      for (const c of matching) {
        lines.push(`Complaint ID: ${c.complaint.id}`);
        lines.push(`Source: ${c.complaint.source} (${c.origin})`);
        lines.push(`Classification (AI Lead): ${c.classification.fraud_type}`);
        lines.push(`Verification Status: ${c.verification_status}`);
        lines.push(`Risk (Backend Baseline): Overall ${c.risk.overall_risk}%, Payment ${c.risk.payment_risk}%`);
        lines.push(`Indicators: ${c.indicators.map((i) => `${i.type}:${i.value}`).join(", ") || "None"}`);
        lines.push(`Narrative: ${c.complaint.narrative}`);
        lines.push("------------------------------------------------------------");
      }
    }

    const blob = new Blob([lines.join("\n")], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `tracegrid_report_${Date.now()}.txt`;
    a.click();
    URL.revokeObjectURL(url);

    setFeedback({
      type: "ok",
      message: "Draft investigative summary exported as a .txt file.",
    });
  };

  const downloadNoticeSummary = (n: (typeof notices)[number]) => {
    const content = [
      "DRAFT — NOT OFFICIALLY ISSUED OR APPROVED",
      `UNDER ${n.section}`,
      `Notice ID: ${n.notice_id}`,
      `Target: ${n.target_id}`,
      `Recipient: ${n.recipient}`,
      `Evidence SHA-256: ${n.evidence_hash}`,
      `Backend File Path: ${n.file_path}`,
      `Generated At: ${n.generated_at}`,
    ].join("\n");
    const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${n.notice_id}_draft.txt`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div>
      <PageHeader
        title={t.pages.reports.title}
        subtitle={t.pages.reports.subtitle}
      />

      <div className="mb-5 flex items-start gap-2.5 rounded-xl border border-status-warning-border bg-status-warning-bg px-4 py-2.5 text-xs text-status-warning">
        <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        <span>
          All generated notices are <strong>draft documents only</strong> and are never
          automatically sent or legally issued. Enforcement actions require review and approval by
          authorized human officers.
        </span>
      </div>

      {/* Report / Notice Generator */}
      <section className="tg-card p-6">
        <h2 className="text-sm font-semibold text-navy">Generate Draft Report or Notice</h2>
        <p className="mt-0.5 text-xs text-ink-secondary">
          Section 79(3)(b) drafts invoke the real backend endpoint{" "}
          <code className="font-mono">POST /api/notices/</code>.
        </p>

        <form onSubmit={handleGenerate} className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="md:col-span-2">
            <label htmlFor="report-type" className="mb-1 block text-xs font-medium text-ink">
              Report / Document Type
            </label>
            <select
              id="report-type"
              value={reportType}
              onChange={(e) => setReportType(e.target.value)}
              className="tg-input"
            >
              {REPORT_TYPES.map((rt) => (
                <option key={rt} value={rt}>
                  {rt}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="target-id" className="mb-1 block text-xs font-medium text-ink">
              Associated Domain / Complaint ID
            </label>
            <input
              id="target-id"
              type="text"
              value={targetId}
              onChange={(e) => setTargetId(e.target.value)}
              placeholder="e.g. sbi-kyc-update.xyz or NCRP-2026-1001"
              className="tg-input font-mono text-xs"
            />
          </div>

          {reportType.includes("Section 79(3)(b)") && (
            <>
              <div>
                <label htmlFor="recipient" className="mb-1 block text-xs font-medium text-ink">
                  Recipient (Intermediary / Registrar)
                </label>
                <input
                  id="recipient"
                  type="text"
                  value={recipient}
                  onChange={(e) => setRecipient(e.target.value)}
                  className="tg-input text-xs"
                />
              </div>
              <div className="md:col-span-2">
                <label htmlFor="ev-hash" className="mb-1 block text-xs font-medium text-ink">
                  Verified Evidence SHA-256 Hash (optional — leave blank if pending)
                </label>
                <input
                  id="ev-hash"
                  type="text"
                  value={evidenceHash}
                  onChange={(e) => setEvidenceHash(e.target.value)}
                  placeholder="Enter verified SHA-256 manifest hash if available"
                  className="tg-input font-mono text-xs"
                />
              </div>
            </>
          )}

          {feedback && (
            <div
              role="status"
              className={`md:col-span-2 flex items-start gap-2 rounded-xl border px-3 py-2 text-xs ${
                feedback.type === "ok"
                  ? "border-status-success-border bg-status-success-bg text-status-success"
                  : "border-status-critical-border bg-status-critical-bg text-status-critical"
              }`}
            >
              {feedback.type === "ok" ? (
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              ) : (
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              )}
              <span>{feedback.message}</span>
            </div>
          )}

          <div className="md:col-span-2 flex justify-end">
            <button type="submit" disabled={generating} className="tg-btn-navy">
              {generating ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <FileText className="h-4 w-4" aria-hidden="true" />
              )}
              {generating ? "Generating..." : "Generate Draft Document"}
            </button>
          </div>
        </form>
      </section>

      {/* Generated Draft Notices Table */}
      <section className="tg-card mt-6 overflow-hidden">
        <div className="border-b border-hairline px-5 py-4">
          <h2 className="text-sm font-semibold text-navy">
            Generated Draft Notices ({notices.length})
          </h2>
          <p className="text-xs text-ink-secondary">
            Saved on the backend under <code className="font-mono">data/evidence/notices/</code>.
          </p>
        </div>

        {notices.length === 0 ? (
          <div className="px-6 py-10 text-center text-sm text-ink-secondary">
            No draft notices generated in this session yet.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full divide-y divide-hairline">
              <thead className="bg-slate-50">
                <tr>
                  <th className="tg-th">Notice ID</th>
                  <th className="tg-th">Report Type</th>
                  <th className="tg-th">Target</th>
                  <th className="tg-th">Generated Date</th>
                  <th className="tg-th">Review Status</th>
                  <th className="tg-th text-right">Download</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline bg-surface">
                {notices.map((n) => (
                  <tr key={n.notice_id} className="hover:bg-slate-50">
                    <td className="tg-td font-mono text-xs font-medium text-navy">{n.notice_id}</td>
                    <td className="tg-td text-xs text-ink">{n.report_type}</td>
                    <td className="tg-td font-mono text-xs text-brand">{n.target_id}</td>
                    <td className="tg-td whitespace-nowrap text-xs text-ink-secondary">
                      {new Date(n.generated_at).toLocaleString("en-IN")}
                    </td>
                    <td className="tg-td">
                      <StatusBadge label={n.status} tone="warning" icon="clock" />
                    </td>
                    <td className="tg-td text-right">
                      <button
                        type="button"
                        onClick={() => downloadNoticeSummary(n)}
                        className="inline-flex items-center gap-1 rounded border border-hairline px-2.5 py-1 text-xs font-medium text-navy hover:bg-slate-50"
                      >
                        <Download className="h-3 w-3" aria-hidden="true" />
                        Draft .TXT
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

export default function ReportsPage() {
  return (
    <Suspense fallback={<div className="p-6 text-sm text-ink-secondary">Loading reports workspace...</div>}>
      <ReportsInner />
    </Suspense>
  );
}
