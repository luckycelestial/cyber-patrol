"use client";

import React, { useState } from "react";
import { CheckCircle2, AlertCircle, ShieldCheck } from "lucide-react";
import type { VerificationStatus } from "@/lib/api";
import { useTraceGrid } from "@/lib/store";
import { VerifyBadge } from "./VerifyBadge";

interface ReviewPanelProps {
  targetId: string;
  currentStatus: VerificationStatus;
  initialNotes?: string;
  aiFinding?: string;
  aiReason?: string;
  sourceLabel?: string;
  onSaved?: (status: VerificationStatus, notes: string) => void;
}

const STATUS_OPTIONS: { value: VerificationStatus; label: string; hint: string }[] = [
  {
    value: "pending",
    label: "Pending Review",
    hint: "Awaiting human analyst inspection.",
  },
  {
    value: "verified_fraud",
    label: "Confirmed",
    hint: "Analyst confirms suspicious activity warrants further action.",
  },
  {
    value: "needs_review",
    label: "Requires Further Examination",
    hint: "Insufficient evidence; escalate for additional investigation.",
  },
  {
    value: "false_positive",
    label: "Benign / False Positive",
    hint: "Legitimate resource or non-fraudulent report.",
  },
];

export function ReviewPanel({
  targetId,
  currentStatus,
  initialNotes = "",
  aiFinding,
  aiReason,
  sourceLabel,
  onSaved,
}: ReviewPanelProps) {
  const { recordVerification } = useTraceGrid();
  const [status, setStatus] = useState<VerificationStatus>(currentStatus);
  const [notes, setNotes] = useState(initialNotes);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; message: string } | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setFeedback(null);
    try {
      await recordVerification(targetId, status, notes.trim());
      setFeedback({
        type: "ok",
        message: "Verification recorded via POST /api/verify/.",
      });
      onSaved?.(status, notes.trim());
    } catch (err) {
      setFeedback({
        type: "err",
        message: err instanceof Error ? err.message : "Failed to save verification.",
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="tg-card p-5">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline pb-3">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-navy" aria-hidden="true" />
          <h3 className="text-sm font-semibold text-ink">Review Finding</h3>
        </div>
        <VerifyBadge status={currentStatus} />
      </div>

      <p className="mt-2 rounded-xl border border-status-info-border bg-status-info-bg px-3 py-2 text-xs text-status-info">
        AI classifications are investigative leads only. Final verification remains under human
        authority.
      </p>

      {(aiFinding || aiReason || sourceLabel) && (
        <dl className="mt-4 grid grid-cols-1 gap-3 rounded-xl border border-hairline bg-canvas p-3 text-xs sm:grid-cols-2">
          {aiFinding && (
            <div>
              <dt className="font-medium text-ink-secondary">AI Finding</dt>
              <dd className="mt-0.5 font-medium text-ink">{aiFinding}</dd>
            </div>
          )}
          {sourceLabel && (
            <div>
              <dt className="font-medium text-ink-secondary">Source</dt>
              <dd className="mt-0.5 text-ink">{sourceLabel}</dd>
            </div>
          )}
          {aiReason && (
            <div className="sm:col-span-2">
              <dt className="font-medium text-ink-secondary">Reason / Basis</dt>
              <dd className="mt-0.5 text-ink">{aiReason}</dd>
            </div>
          )}
        </dl>
      )}

      <form onSubmit={handleSubmit} className="mt-4 space-y-4">
        <div>
          <label
            htmlFor={`verify-status-${targetId}`}
            className="mb-1.5 block text-xs font-medium text-ink"
          >
            Verification Verdict for <span className="font-mono text-navy">{targetId}</span>
          </label>
          <select
            id={`verify-status-${targetId}`}
            value={status}
            onChange={(e) => setStatus(e.target.value as VerificationStatus)}
            className="tg-input"
          >
            {STATUS_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label} — {opt.hint}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label
            htmlFor={`verify-notes-${targetId}`}
            className="mb-1.5 block text-xs font-medium text-ink"
          >
            Investigator Remarks
          </label>
          <textarea
            id={`verify-notes-${targetId}`}
            rows={3}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Record supporting observations, evidence checks, or escalation notes..."
            className="tg-input"
          />
        </div>

        {feedback && (
          <div
            role="status"
            className={`flex items-start gap-2 rounded-xl border px-3 py-2 text-xs ${
              feedback.type === "ok"
                ? "border-status-success-border bg-status-success-bg text-status-success"
                : "border-status-critical-border bg-status-critical-bg text-status-critical"
            }`}
          >
            {feedback.type === "ok" ? (
              <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            ) : (
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            )}
            <span>{feedback.message}</span>
          </div>
        )}

        <div className="flex justify-end">
          <button type="submit" disabled={saving} className="tg-btn-navy">
            {saving ? "Saving..." : "Record Verdict"}
          </button>
        </div>
      </form>
    </div>
  );
}
