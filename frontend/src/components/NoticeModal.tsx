<<<<<<< HEAD
"use client";

import React, { useState } from "react";
import { createNoticeDraft, type NoticeResponse } from "@/lib/api";
=======
import { X, FileText } from "lucide-react";
>>>>>>> origin/ui-updates

interface NoticeModalProps {
  targetId: string;
  open: boolean;
  onClose?: () => void;
<<<<<<< HEAD
}

export function NoticeModal({ targetId, open, onClose }: NoticeModalProps) {
  const [noticeId, setNoticeId] = useState(`NOTICE-${targetId.replace(/[^a-zA-Z0-9_-]/g, "-")}`);
  const [recipient, setRecipient] = useState("abuse@example-registrar.invalid");
  const [evidenceHash, setEvidenceHash] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<NoticeResponse | null>(null);

=======
  children?: React.ReactNode;
}

export function NoticeModal({ targetId, open, onClose, children }: NoticeModalProps) {
>>>>>>> origin/ui-updates
  if (!open) return null;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setResult(null);
    try {
      const res = await createNoticeDraft({
        notice_id: noticeId.trim(),
        target_id: targetId,
        section: "Section 79(3)(b) IT Act, 2000",
        recipient: recipient.trim(),
        evidence_hash: evidenceHash.trim() || "NOT_CAPTURED",
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate draft notice.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
<<<<<<< HEAD
    <div className="rounded-lg border border-slate-700 bg-slate-900 p-6 mt-4">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold">Draft Section 79(3)(b) Notice — {targetId}</h2>
          <p className="text-xs text-slate-400 mt-1">
            Generates a local plain-text draft only. No notice is automatically transmitted or legally reviewed.
          </p>
        </div>
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            className="text-xs text-slate-400 hover:text-white border border-slate-700 rounded px-2 py-1"
          >
            Close
          </button>
        )}
      </div>

      <form onSubmit={handleSubmit} className="mt-4 space-y-3">
        <div>
          <label className="block text-xs text-slate-400 mb-1">Notice ID</label>
          <input
            type="text"
            required
            value={noticeId}
            onChange={(e) => setNoticeId(e.target.value)}
            className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
          />
        </div>
        <div>
          <label className="block text-xs text-slate-400 mb-1">Recipient (Intermediary / Abuse Desk)</label>
          <input
            type="text"
            required
            value={recipient}
            onChange={(e) => setRecipient(e.target.value)}
            className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
          />
        </div>
        <div>
          <label className="block text-xs text-slate-400 mb-1">Evidence SHA-256 (optional)</label>
          <input
            type="text"
            value={evidenceHash}
            onChange={(e) => setEvidenceHash(e.target.value)}
            placeholder="Paste manifest SHA-256 if available"
            className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
          />
        </div>
        <button
          type="submit"
          disabled={submitting}
          className="rounded bg-amber-600 hover:bg-amber-500 disabled:opacity-50 px-4 py-2 text-sm font-medium text-white"
        >
          {submitting ? "Generating Draft..." : "Generate Draft Notice"}
        </button>
      </form>

      {error && (
        <div className="mt-4 rounded border border-red-800 bg-red-950/60 p-3 text-sm text-red-300">
          {error}
        </div>
      )}

      {result && (
        <div className="mt-4 rounded border border-emerald-800 bg-emerald-950/50 p-3 text-sm text-emerald-200 space-y-1">
          <div className="font-semibold">Draft created ({result.status})</div>
          <div className="text-xs break-all">File: {result.file_path}</div>
          <div className="text-xs text-emerald-300/80">{result.disclaimer}</div>
        </div>
      )}
=======
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
      role="dialog"
      aria-modal="true"
    >
      <div className="w-full max-w-xl rounded-[14px] border border-hairline bg-surface p-6 shadow-elevated">
        <div className="flex items-center justify-between border-b border-hairline pb-3">
          <div className="flex items-center gap-2">
            <FileText className="h-4 w-4 text-navy" aria-hidden="true" />
            <h2 className="text-base font-semibold text-ink">
              Draft Section 79(3)(b) Notice — {targetId}
            </h2>
          </div>
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg p-1.5 text-ink-secondary hover:bg-slate-100 hover:text-ink"
              aria-label="Close modal"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
        <div className="mt-4">{children}</div>
      </div>
>>>>>>> origin/ui-updates
    </div>
  );
}
