"use client";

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
  );
}
