"use client";

<<<<<<< HEAD
import React, { useState } from "react";
import Link from "next/link";
import {
  ingestComplaint,
  type Indicator,
  type IndicatorType,
  type TriageResponse,
} from "@/lib/api";
import { RiskGauge } from "@/components/RiskGauge";
import { VerifyBadge } from "@/components/VerifyBadge";

export default function UploadPage() {
  const [complaintId, setComplaintId] = useState("DEMO-2026-0001");
  const [source, setSource] = useState("manual");
  const [amountInr, setAmountInr] = useState("");
  const [narrative, setNarrative] = useState(
    "Victim received an SMS warning of account freeze and was asked to update KYC at https://example-kyc-check.invalid or pay sbikyc.verify@okaxis."
  );
  const [extraType, setExtraType] = useState<IndicatorType>("domain");
  const [extraValue, setExtraValue] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<TriageResponse | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setResult(null);

    const indicators: Indicator[] = [];
    if (extraValue.trim()) {
      indicators.push({
        type: extraType,
        value: extraValue.trim(),
        confidence: 0.9,
        source: "investigator",
        metadata: {},
      });
    }

    try {
      const parsedAmount = amountInr.trim() ? Number(amountInr) : undefined;
      if (parsedAmount !== undefined && (Number.isNaN(parsedAmount) || parsedAmount < 0)) {
        throw new Error("Amount (INR) must be a non-negative number.");
      }
      const res = await ingestComplaint({
        id: complaintId.trim(),
        source: source.trim() || "manual",
        narrative,
        amount_inr: parsedAmount,
        indicators,
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit complaint.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="p-8 max-w-4xl mx-auto space-y-6">
      <div>
        <h1 className="text-2xl font-bold mb-1">Upload Complaint / Triage</h1>
        <p className="text-slate-400 text-sm">
          Submit a complaint narrative for indicator extraction, exact blacklist correlation, rule-based
          classification, and risk scoring. Results require investigator verification.
        </p>
      </div>

      <form
        onSubmit={handleSubmit}
        className="rounded-lg border border-slate-800 bg-slate-900 p-6 space-y-4"
      >
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div>
            <label className="block text-xs text-slate-400 mb-1">Complaint ID</label>
            <input
              type="text"
              required
              value={complaintId}
              onChange={(e) => setComplaintId(e.target.value)}
              className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Source</label>
            <input
              type="text"
              value={source}
              onChange={(e) => setSource(e.target.value)}
              className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Amount (INR, optional)</label>
            <input
              type="number"
              min="0"
              step="0.01"
              value={amountInr}
              onChange={(e) => setAmountInr(e.target.value)}
              placeholder="e.g. 25000"
              className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
            />
          </div>
        </div>

        <div>
          <label className="block text-xs text-slate-400 mb-1">Complaint Narrative</label>
          <textarea
            rows={4}
            required
            value={narrative}
            onChange={(e) => setNarrative(e.target.value)}
            className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div>
            <label className="block text-xs text-slate-400 mb-1">Optional Indicator Type</label>
            <select
              value={extraType}
              onChange={(e) => setExtraType(e.target.value as IndicatorType)}
              className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
            >
              <option value="domain">domain</option>
              <option value="url">url</option>
              <option value="upi_id">upi_id</option>
              <option value="phone">phone</option>
              <option value="email">email</option>
              <option value="crypto">crypto</option>
            </select>
          </div>
          <div className="sm:col-span-2">
            <label className="block text-xs text-slate-400 mb-1">Optional Indicator Value</label>
            <input
              type="text"
              value={extraValue}
              onChange={(e) => setExtraValue(e.target.value)}
              placeholder="e.g. example-kyc-check.invalid"
              className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
            />
          </div>
        </div>

        <button
          type="submit"
          disabled={submitting}
          className="rounded bg-blue-600 hover:bg-blue-500 disabled:opacity-50 px-5 py-2 text-sm font-medium text-white"
        >
          {submitting ? "Running Triage..." : "Run Triage Pipeline"}
        </button>
      </form>

      {error && (
        <div className="rounded-lg border border-red-800 bg-red-950/50 p-4 text-sm text-red-300">
          {error}
        </div>
      )}

      {result && (
        <section className="rounded-lg border border-slate-800 bg-slate-900 p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold">Triage Result: {result.complaint_id}</h2>
              <p className="text-xs text-slate-400 mt-1">
                Preliminary rule-based output. A risk score does not prove fraud.
              </p>
            </div>
            <VerifyBadge status={result.status} />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <RiskGauge score={result.risk.overall_risk} label="Overall Risk Score" />
            <RiskGauge score={result.risk.payment_risk} label="Payment Risk Score" />
          </div>

          <div className="rounded border border-slate-800 bg-slate-950 p-4 space-y-2 text-sm">
            <div>
              <span className="text-slate-400">Classification:</span>{" "}
              <span className="font-semibold">{result.classification.fraud_type}</span>
            </div>
            <div className="text-slate-300">{result.classification.explanation}</div>
            <div>
              <span className="text-slate-400">Red Flags:</span>{" "}
              {result.red_flags.length > 0 ? result.red_flags.join(", ") : "None detected"}
            </div>
          </div>

          <div>
            <h3 className="text-sm font-semibold mb-2">
              Extracted & Merged Indicators ({result.indicators.length})
            </h3>
            {result.indicators.length === 0 ? (
              <p className="text-sm text-slate-400">No indicators found.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-800 text-slate-400 uppercase">
                    <tr>
                      <th className="py-2 pr-4">Type</th>
                      <th className="py-2 pr-4">Value</th>
                      <th className="py-2 pr-4">Source</th>
                      <th className="py-2 pr-4">Confidence</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/80">
                    {result.indicators.map((ind, idx) => (
                      <tr key={`${ind.type}-${ind.value}-${idx}`}>
                        <td className="py-2 pr-4 font-mono">{ind.type}</td>
                        <td className="py-2 pr-4 break-all">{ind.value}</td>
                        <td className="py-2 pr-4">{ind.source}</td>
                        <td className="py-2 pr-4">{ind.confidence}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div>
            <Link href="/verify" className="text-sm text-blue-400 hover:text-blue-300 underline">
              Review in Verification Queue →
            </Link>
          </div>
        </section>
      )}
    </main>
=======
import React, { useMemo, useRef, useState } from "react";
import Link from "next/link";
import * as XLSX from "xlsx";
import {
  AlertCircle,
  CheckCircle2,
  Database,
  Eye,
  FileSpreadsheet,
  Globe,
  Loader2,
  Plus,
  Search,
  Upload,
  X,
} from "lucide-react";
import { ingestComplaint, type Complaint } from "@/lib/api";
import { useTraceGrid } from "@/lib/store";
import { getTranslation } from "@/lib/i18n";
import type { ProcessedComplaint } from "@/lib/demoData";
import { PageHeader } from "@/components/PageHeader";
import { DataOriginBadge, StatusBadge } from "@/components/StatusBadge";
import { VerifyBadge } from "@/components/VerifyBadge";
import { ReviewPanel } from "@/components/ReviewPanel";
import { CopyButton } from "@/components/CopyButton";

function refangText(text: string): string {
  return text
    .replaceAll("hxxps://", "https://")
    .replaceAll("hxxp://", "http://")
    .replaceAll("[.]", ".")
    .replaceAll("(.)", ".");
}

function normalizeRow(raw: Record<string, unknown>, idx: number): Complaint | null {
  const get = (keys: string[]) => {
    for (const k of keys) {
      const found = Object.keys(raw).find((rk) => rk.trim().toLowerCase() === k);
      if (found && raw[found] !== undefined && raw[found] !== null && String(raw[found]).trim() !== "") {
        return String(raw[found]).trim();
      }
    }
    return "";
  };

  const id = get(["complaint_id", "id", "ack_no", "acknowledgement_no"]) || `CMP-${Date.now()}-${idx + 1}`;
  const rawNarrative = get(["narrative", "description", "details", "complaint_text", "remarks"]);
  const extraUrl = get(["url", "website", "domain"]);
  const extraUpi = get(["upi_id", "upi", "payment_id"]);
  const extraPhone = get(["phone", "mobile", "contact"]);
  const source = get(["source", "channel"]) || "NCRP Upload";
  const reportedAt = get(["reported_at", "date", "created_at"]);
  const amountStr = get(["amount_inr", "amount", "loss_amount"]);
  const amountVal = amountStr ? Number(amountStr.replace(/[^\d.]/g, "")) : null;

  const parts = [rawNarrative];
  if (extraUrl && !rawNarrative.includes(extraUrl)) parts.push(`URL: ${extraUrl}`);
  if (extraUpi && !rawNarrative.includes(extraUpi)) parts.push(`UPI: ${extraUpi}`);
  if (extraPhone && !rawNarrative.includes(extraPhone)) parts.push(`Phone: ${extraPhone}`);
  const narrative = refangText(parts.filter(Boolean).join(" ").trim());

  if (!narrative) return null;

  return {
    id,
    source,
    narrative,
    reported_at: reportedAt && !Number.isNaN(Date.parse(reportedAt)) ? new Date(reportedAt).toISOString() : new Date().toISOString(),
    amount_inr: amountVal !== null && Number.isFinite(amountVal) ? amountVal : null,
  };
}

export default function UploadPage() {
  const {
    lang,
    complaints,
    addProcessedComplaint,
    loadDemoDataset,
    loadingDemo,
    demoModeActive,
    globalSearch,
  } = useTraceGrid();
  const t = getTranslation(lang);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [processing, setProcessing] = useState(false);
  const [progress, setProgress] = useState<{ done: number; total: number }>({ done: 0, total: 0 });
  const [uploadSummary, setUploadSummary] = useState<{
    succeeded: number;
    failed: number;
    errors: string[];
  } | null>(null);

  // Manual entry state
  const [showManualForm, setShowManualForm] = useState(false);
  const [manualId, setManualId] = useState("");
  const [manualSource, setManualSource] = useState("NCRP");
  const [manualAmount, setManualAmount] = useState("");
  const [manualNarrative, setManualNarrative] = useState("");
  const [manualError, setManualError] = useState<string | null>(null);
  const [manualSubmitting, setManualSubmitting] = useState(false);

  // Table search & filter
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [selectedComplaint, setSelectedComplaint] = useState<ProcessedComplaint | null>(null);

  const processFile = async (file: File) => {
    setUploadSummary(null);
    const ext = file.name.split(".").pop()?.toLowerCase() || "";
    if (!["csv", "xlsx", "xls"].includes(ext)) {
      setUploadSummary({
        succeeded: 0,
        failed: 1,
        errors: ["Unsupported file format. Please upload a .csv, .xlsx, or .xls file."],
      });
      return;
    }

    setProcessing(true);
    setProgress({ done: 0, total: 0 });

    try {
      const buffer = await file.arrayBuffer();
      const workbook = XLSX.read(buffer, { type: "array" });
      const sheetName = workbook.SheetNames[0];
      if (!sheetName) {
        setUploadSummary({ succeeded: 0, failed: 1, errors: ["File contains no sheets."] });
        return;
      }
      const sheet = workbook.Sheets[sheetName];
      const rows = XLSX.utils.sheet_to_json<Record<string, unknown>>(sheet, { defval: "" });
      if (rows.length === 0) {
        setUploadSummary({ succeeded: 0, failed: 1, errors: ["File contains no data rows."] });
        return;
      }

      const parsed: Complaint[] = [];
      const errors: string[] = [];
      rows.forEach((row, idx) => {
        const c = normalizeRow(row, idx);
        if (c) parsed.push(c);
        else errors.push(`Row ${idx + 2}: missing narrative/description/URL content.`);
      });

      if (parsed.length === 0) {
        setUploadSummary({
          succeeded: 0,
          failed: rows.length,
          errors: errors.length ? errors.slice(0, 5) : ["No valid complaint rows found."],
        });
        return;
      }

      setProgress({ done: 0, total: parsed.length });
      let succeeded = 0;
      let failed = 0;

      for (let i = 0; i < parsed.length; i++) {
        const c = parsed[i];
        try {
          const res = await ingestComplaint(c);
          addProcessedComplaint({
            complaint: c,
            indicators: res.indicators || [],
            classification: res.classification,
            risk: res.risk,
            processed_at: new Date().toISOString(),
            origin: "live_api",
            verification_status: "pending",
          });
          succeeded += 1;
        } catch (err) {
          failed += 1;
          errors.push(
            `${c.id}: ${err instanceof Error ? err.message : "Backend API upload failed"}`
          );
        }
        setProgress({ done: i + 1, total: parsed.length });
      }

      setUploadSummary({ succeeded, failed, errors: errors.slice(0, 8) });
    } catch (err) {
      setUploadSummary({
        succeeded: 0,
        failed: 1,
        errors: [err instanceof Error ? err.message : "Failed to parse uploaded file."],
      });
    } finally {
      setProcessing(false);
    }
  };

  const handleManualSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setManualError(null);
    if (!manualNarrative.trim()) {
      setManualError("Please enter a complaint narrative containing text, URLs, UPI IDs, or phone numbers.");
      return;
    }

    const complaint: Complaint = {
      id: manualId.trim() || `NCRP-MAN-${Date.now().toString().slice(-6)}`,
      source: manualSource.trim() || "manual",
      narrative: refangText(manualNarrative.trim()),
      reported_at: new Date().toISOString(),
      amount_inr: manualAmount ? Number(manualAmount) : null,
    };

    setManualSubmitting(true);
    try {
      const res = await ingestComplaint(complaint);
      addProcessedComplaint({
        complaint,
        indicators: res.indicators || [],
        classification: res.classification,
        risk: res.risk,
        processed_at: new Date().toISOString(),
        origin: "live_api",
        verification_status: "pending",
      });
      setManualId("");
      setManualAmount("");
      setManualNarrative("");
      setShowManualForm(false);
      setUploadSummary({ succeeded: 1, failed: 0, errors: [] });
    } catch (err) {
      setManualError(err instanceof Error ? err.message : "Failed to ingest complaint via API.");
    } finally {
      setManualSubmitting(false);
    }
  };

  const filtered = useMemo(() => {
    const q = (search || globalSearch).trim().toLowerCase();
    return complaints.filter((item) => {
      if (statusFilter !== "all" && item.verification_status !== statusFilter) return false;
      if (!q) return true;
      return (
        item.complaint.id.toLowerCase().includes(q) ||
        item.complaint.narrative.toLowerCase().includes(q) ||
        item.classification.fraud_type.toLowerCase().includes(q) ||
        item.indicators.some((ind) => ind.value.toLowerCase().includes(q))
      );
    });
  }, [complaints, search, globalSearch, statusFilter]);

  return (
    <div>
      <PageHeader
        title={t.pages.complaints.title}
        subtitle={t.pages.complaints.subtitle}
        badge={
          demoModeActive ? (
            <span className="inline-flex items-center rounded-md border border-hairline bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-ink-secondary">
              Demo Dataset
            </span>
          ) : undefined
        }
        actions={
          <>
            <button
              type="button"
              onClick={() => loadDemoDataset()}
              disabled={loadingDemo}
              className="tg-btn-secondary"
            >
              <Database className="h-4 w-4" aria-hidden="true" />
              {loadingDemo ? "Loading..." : t.topbar.loadDemo}
            </button>
            <button
              type="button"
              onClick={() => setShowManualForm((v) => !v)}
              className="tg-btn-primary"
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              {showManualForm ? "Hide Manual Form" : "Add Manual Complaint"}
            </button>
          </>
        }
      />

      {/* Subtle neutral note inside Complaints page when demo dataset is loaded */}
      {demoModeActive && (
        <div className="mb-5 flex items-start gap-2.5 rounded-xl border border-hairline bg-surface px-4 py-3 text-xs text-ink-secondary shadow-card">
          <span className="mt-0.5 inline-flex shrink-0 rounded border border-hairline bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-ink-secondary">
            Demo Dataset
          </span>
          <span>
            Currently loaded demonstration records come from{" "}
            <code className="rounded bg-canvas px-1 py-0.5 font-mono text-[11px] text-ink">
              data/seed/tracegrid_synthetic_demo_complaints.csv
            </code>{" "}
            (18 fictional complaints using reserved example domains, processed through{" "}
            <code className="font-mono text-[11px] text-ink">POST /api/upload/</code>). These are
            not real victim records.
          </span>
        </div>
      )}

      {/* Upload Dropzone */}
      <section className="tg-card p-6">
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            const file = e.dataTransfer.files?.[0];
            if (file) processFile(file);
          }}
          className={`flex flex-col items-center justify-center rounded-[14px] border-2 border-dashed px-6 py-10 text-center transition-colors ${
            dragging
              ? "border-brand bg-brand-subtle"
              : "border-slate-300 bg-canvas hover:border-brand/60"
          }`}
        >
          <div className="rounded-full bg-surface p-3 shadow-card">
            <FileSpreadsheet className="h-6 w-6 text-navy" aria-hidden="true" />
          </div>
          <h2 className="mt-3 text-sm font-semibold text-navy">
            Drag and drop NCRP complaint file here
          </h2>
          <p className="mt-1 max-w-lg text-xs text-ink-secondary">
            Supported formats: <strong>.CSV, .XLSX, .XLS</strong>. Expected columns:{" "}
            <code className="rounded bg-slate-200/70 px-1 py-0.5 font-mono text-[11px]">
              complaint_id
            </code>
            ,{" "}
            <code className="rounded bg-slate-200/70 px-1 py-0.5 font-mono text-[11px]">
              narrative
            </code>{" "}
            (optional: <code className="font-mono text-[11px]">url, upi_id, phone, reported_at, amount_inr, source</code>).
            Each row is sent to <code className="font-mono text-[11px]">POST /api/upload/</code>.
          </p>

          <input
            ref={fileInputRef}
            type="file"
            accept=".csv,.xlsx,.xls"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) processFile(file);
              e.target.value = "";
            }}
          />
          <button
            type="button"
            disabled={processing}
            onClick={() => fileInputRef.current?.click()}
            className="tg-btn-navy mt-4"
          >
            {processing ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <Upload className="h-4 w-4" aria-hidden="true" />
            )}
            {processing ? "Processing File..." : "Select CSV / XLSX File"}
          </button>
        </div>

        {/* Upload progress */}
        {processing && progress.total > 0 && (
          <div className="mt-4">
            <div className="mb-1 flex justify-between text-xs text-ink-secondary">
              <span>Processing rows via POST /api/upload/</span>
              <span>
                {progress.done} / {progress.total}
              </span>
            </div>
            <div className="h-2 w-full overflow-hidden rounded bg-slate-100">
              <div
                className="h-full bg-brand transition-all"
                style={{ width: `${Math.round((progress.done / progress.total) * 100)}%` }}
              />
            </div>
          </div>
        )}

        {/* Upload summary / errors */}
        {uploadSummary && (
          <div
            role="status"
            className={`mt-4 rounded-xl border p-3.5 text-xs ${
              uploadSummary.failed === 0
                ? "border-status-success-border bg-status-success-bg text-status-success"
                : uploadSummary.succeeded > 0
                ? "border-status-warning-border bg-status-warning-bg text-status-warning"
                : "border-status-critical-border bg-status-critical-bg text-status-critical"
            }`}
          >
            <div className="flex items-center gap-2 font-semibold">
              {uploadSummary.failed === 0 ? (
                <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
              ) : (
                <AlertCircle className="h-4 w-4" aria-hidden="true" />
              )}
              <span>
                Processed: {uploadSummary.succeeded} succeeded, {uploadSummary.failed} failed.
              </span>
            </div>
            {uploadSummary.errors.length > 0 && (
              <ul className="mt-2 list-disc space-y-0.5 pl-5 text-ink">
                {uploadSummary.errors.map((err, i) => (
                  <li key={i}>{err}</li>
                ))}
              </ul>
            )}
          </div>
        )}
      </section>

      {/* Manual complaint entry form */}
      {showManualForm && (
        <section className="tg-card mt-6 p-6">
          <h2 className="text-sm font-semibold text-navy">Manual Complaint Ingestion</h2>
          <p className="mt-0.5 text-xs text-ink-secondary">
            Submit an individual complaint directly to{" "}
            <code className="font-mono">POST /api/upload/</code>.
          </p>
          <form onSubmit={handleManualSubmit} className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div>
              <label htmlFor="manual-id" className="mb-1 block text-xs font-medium text-ink">
                Complaint ID (optional)
              </label>
              <input
                id="manual-id"
                type="text"
                value={manualId}
                onChange={(e) => setManualId(e.target.value)}
                placeholder="e.g. NCRP-2026-2001"
                className="tg-input"
              />
            </div>
            <div>
              <label htmlFor="manual-source" className="mb-1 block text-xs font-medium text-ink">
                Source
              </label>
              <input
                id="manual-source"
                type="text"
                value={manualSource}
                onChange={(e) => setManualSource(e.target.value)}
                placeholder="NCRP / 1930-Helpline"
                className="tg-input"
              />
            </div>
            <div>
              <label htmlFor="manual-amount" className="mb-1 block text-xs font-medium text-ink">
                Reported Amount (INR, optional)
              </label>
              <input
                id="manual-amount"
                type="number"
                min="0"
                step="0.01"
                value={manualAmount}
                onChange={(e) => setManualAmount(e.target.value)}
                placeholder="0"
                className="tg-input"
              />
            </div>
            <div className="sm:col-span-3">
              <label htmlFor="manual-narrative" className="mb-1 block text-xs font-medium text-ink">
                Complaint Narrative <span className="text-status-critical">*</span>
              </label>
              <textarea
                id="manual-narrative"
                rows={4}
                required
                value={manualNarrative}
                onChange={(e) => setManualNarrative(e.target.value)}
                placeholder="Paste complaint narrative including suspicious URLs, UPI IDs, or phone numbers..."
                className="tg-input"
              />
            </div>
            {manualError && (
              <div className="sm:col-span-3 rounded border border-status-critical-border bg-status-critical-bg px-3 py-2 text-xs text-status-critical">
                {manualError}
              </div>
            )}
            <div className="sm:col-span-3 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowManualForm(false)}
                className="tg-btn-secondary"
              >
                Cancel
              </button>
              <button type="submit" disabled={manualSubmitting} className="tg-btn-primary">
                {manualSubmitting ? "Submitting..." : "Submit for Triage"}
              </button>
            </div>
          </form>
        </section>
      )}

      {/* Processed Complaints Table */}
      <section className="tg-card mt-6 overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-hairline px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-sm font-semibold text-navy">
              Processed Complaints ({filtered.length})
            </h2>
            <p className="text-xs text-ink-secondary">
              Search by complaint ID, narrative, category or extracted indicator.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative w-full sm:w-60">
              <Search
                className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted"
                aria-hidden="true"
              />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filter complaints..."
                aria-label="Filter complaints"
                className="tg-input py-1.5 pl-8 text-xs"
              />
            </div>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              aria-label="Filter by verification status"
              className="tg-input w-auto py-1.5 text-xs"
            >
              <option value="all">All Statuses</option>
              <option value="pending">Pending Review</option>
              <option value="verified_fraud">Confirmed</option>
              <option value="needs_review">Requires Examination</option>
              <option value="false_positive">Benign / False Positive</option>
            </select>
          </div>
        </div>

        {filtered.length === 0 ? (
          <div className="px-6 py-12 text-center text-sm text-ink-secondary">
            {complaints.length === 0
              ? "No complaints uploaded yet. Drop a CSV/XLSX file above or click Load Demo Data."
              : "No complaints match the current filter."}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full divide-y divide-hairline">
              <thead className="bg-slate-50">
                <tr>
                  <th className="tg-th">Complaint ID</th>
                  <th className="tg-th">Date</th>
                  <th className="tg-th">Category (AI)</th>
                  <th className="tg-th">Extracted URLs</th>
                  <th className="tg-th">Identifiers</th>
                  <th className="tg-th">Source</th>
                  <th className="tg-th">Status</th>
                  <th className="tg-th text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline bg-surface">
                {filtered.map((item) => {
                  const urls = item.indicators.filter((i) => i.type === "url" || i.type === "domain");
                  const others = item.indicators.filter((i) => i.type !== "url" && i.type !== "domain");
                  return (
                    <tr key={item.complaint.id} className="hover:bg-slate-50">
                      <td className="tg-td font-mono text-xs font-medium text-navy">
                        {item.complaint.id}
                      </td>
                      <td className="tg-td whitespace-nowrap text-xs text-ink-secondary">
                        {item.complaint.reported_at
                          ? new Date(item.complaint.reported_at).toLocaleDateString("en-IN")
                          : "—"}
                      </td>
                      <td className="tg-td text-xs capitalize text-ink">
                        {item.classification.fraud_type.replaceAll("_", " ")}
                      </td>
                      <td className="tg-td text-xs">
                        {urls.length > 0 ? (
                          <div className="flex flex-col gap-1">
                            {urls.slice(0, 2).map((u, i) => (
                              <span
                                key={i}
                                className="max-w-[200px] truncate font-mono text-[11px] text-brand"
                                title={u.value}
                              >
                                {u.value}
                              </span>
                            ))}
                            {urls.length > 2 && (
                              <span className="text-[11px] text-ink-muted">+{urls.length - 2} more</span>
                            )}
                          </div>
                        ) : (
                          <span className="text-ink-muted">—</span>
                        )}
                      </td>
                      <td className="tg-td text-xs">
                        {others.length > 0 ? (
                          <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-ink">
                            {others.length} indicator{others.length > 1 ? "s" : ""}
                          </span>
                        ) : (
                          <span className="text-ink-muted">0</span>
                        )}
                      </td>
                      <td className="tg-td">
                        <DataOriginBadge isDemo={item.origin === "demo_synthetic"} />
                      </td>
                      <td className="tg-td">
                        <VerifyBadge status={item.verification_status} />
                      </td>
                      <td className="tg-td text-right">
                        <button
                          type="button"
                          onClick={() => setSelectedComplaint(item)}
                          className="inline-flex items-center gap-1 rounded border border-hairline bg-surface px-2.5 py-1 text-xs font-medium text-navy hover:bg-slate-50"
                        >
                          <Eye className="h-3 w-3" aria-hidden="true" />
                          Details
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Complaint Details Drawer / Modal */}
      {selectedComplaint && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-slate-900/40"
          role="dialog"
          aria-modal="true"
          aria-label={`Complaint details ${selectedComplaint.complaint.id}`}
        >
          <div className="flex h-full w-full max-w-2xl flex-col bg-surface shadow-elevated">
            <div className="flex items-center justify-between border-b border-hairline px-6 py-4">
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="font-mono text-base font-semibold text-navy">
                    {selectedComplaint.complaint.id}
                  </h2>
                  <DataOriginBadge isDemo={selectedComplaint.origin === "demo_synthetic"} />
                </div>
                <p className="mt-0.5 text-xs text-ink-secondary">
                  Source: {selectedComplaint.complaint.source} • Processed{" "}
                  {new Date(selectedComplaint.processed_at).toLocaleString("en-IN")}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedComplaint(null)}
                className="rounded-lg p-1.5 text-ink-secondary hover:bg-slate-100 hover:text-ink"
                aria-label="Close complaint details"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="flex-1 space-y-5 overflow-y-auto p-6">
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-ink-secondary">
                  Complaint Narrative
                </h3>
                <p className="mt-1.5 rounded-xl border border-hairline bg-canvas p-3 text-sm leading-relaxed text-ink">
                  {selectedComplaint.complaint.narrative}
                </p>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div className="rounded-xl border border-hairline bg-canvas p-3">
                  <div className="text-[11px] text-ink-secondary">Reported Amount</div>
                  <div className="mt-0.5 text-sm font-semibold text-navy">
                    {selectedComplaint.complaint.amount_inr != null
                      ? `₹${selectedComplaint.complaint.amount_inr.toLocaleString("en-IN")}`
                      : "Not specified"}
                  </div>
                </div>
                <div className="rounded-xl border border-hairline bg-canvas p-3">
                  <div className="text-[11px] text-ink-secondary">Backend Risk Score</div>
                  <div className="mt-0.5 text-sm font-semibold text-navy">
                    {selectedComplaint.risk.overall_risk}% (Payment: {selectedComplaint.risk.payment_risk}%)
                  </div>
                </div>
                <div className="rounded-xl border border-hairline bg-canvas p-3">
                  <div className="text-[11px] text-ink-secondary">AI Classification</div>
                  <div className="mt-0.5 text-sm font-semibold capitalize text-navy">
                    {selectedComplaint.classification.fraud_type.replaceAll("_", " ")}
                  </div>
                </div>
              </div>

              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-ink-secondary">
                  Extracted Indicators ({selectedComplaint.indicators.length})
                </h3>
                {selectedComplaint.indicators.length === 0 ? (
                  <p className="mt-1 text-xs text-ink-secondary">No indicators extracted by backend regex.</p>
                ) : (
                  <ul className="mt-2 divide-y divide-hairline rounded-xl border border-hairline">
                    {selectedComplaint.indicators.map((ind, i) => (
                      <li key={i} className="flex items-center justify-between gap-3 px-3 py-2 text-xs">
                        <div className="min-w-0">
                          <StatusBadge label={ind.type.toUpperCase()} tone="info" />
                          <span className="ml-2 break-all font-mono text-ink">{ind.value}</span>
                        </div>
                        <div className="flex shrink-0 items-center gap-1.5">
                          <CopyButton text={ind.value} />
                          {ind.type === "url" && (
                            <Link
                              href={`/investigate?url=${encodeURIComponent(ind.value)}`}
                              className="inline-flex items-center gap-1 rounded border border-hairline px-2 py-1 text-[11px] font-medium text-brand hover:bg-brand-subtle"
                            >
                              <Globe className="h-3 w-3" aria-hidden="true" />
                              Investigate
                            </Link>
                          )}
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <ReviewPanel
                targetId={selectedComplaint.complaint.id}
                currentStatus={selectedComplaint.verification_status}
                initialNotes={selectedComplaint.analyst_notes}
                aiFinding={selectedComplaint.classification.fraud_type.replaceAll("_", " ")}
                aiReason={selectedComplaint.classification.explanation}
                sourceLabel={selectedComplaint.complaint.source}
                onSaved={(status, notes) => {
                  setSelectedComplaint((prev) =>
                    prev ? { ...prev, verification_status: status, analyst_notes: notes } : prev
                  );
                }}
              />
            </div>
          </div>
        </div>
      )}
    </div>
>>>>>>> origin/ui-updates
  );
}
