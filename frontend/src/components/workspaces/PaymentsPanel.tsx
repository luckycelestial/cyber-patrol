"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import { CreditCard, Database, Eye, Info, Search, X } from "lucide-react";
import { useTraceGrid } from "@/lib/store";
import { getTranslation } from "@/lib/i18n";
import { DEMO_BLACKLIST_UPIS, parseExtendedIndicators } from "@/lib/demoData";
import { PageHeader } from "@/components/PageHeader";
import { DataOriginBadge, StatusBadge } from "@/components/StatusBadge";
import { VerifyBadge } from "@/components/VerifyBadge";
import { RiskGauge } from "@/components/RiskGauge";
import { CopyButton } from "@/components/CopyButton";
import { ReviewPanel } from "@/components/ReviewPanel";
import type { VerificationStatus } from "@/lib/api";

interface PaymentRecord {
  id: string;
  complaintId: string;
  website: string;
  method: "UPI" | "Crypto" | "QR / UPI (Reported)";
  identifier: string;
  redFlags: { label: string; explanation: string }[];
  paymentRisk: number;
  status: VerificationStatus;
  amountInr: number | null;
  narrative: string;
  timestamp: string;
  isDemo: boolean;
}

export function PaymentsPanel() {
  const { lang, complaints, demoModeActive, loadDemoDataset, loadingDemo } = useTraceGrid();
  const t = getTranslation(lang);

  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<PaymentRecord | null>(null);

  const records = useMemo<PaymentRecord[]>(() => {
    const freqMap = new Map<string, number>();
    for (const c of complaints) {
      for (const ind of c.indicators) {
        if (ind.type === "upi_id") {
          const k = ind.value.toLowerCase();
          freqMap.set(k, (freqMap.get(k) || 0) + 1);
        }
      }
    }

    const list: PaymentRecord[] = [];
    for (const c of complaints) {
      const urlInd = c.indicators.find((i) => i.type === "url" || i.type === "domain");
      let website = "Not specified";
      if (urlInd) {
        try {
          website = new URL(urlInd.value).hostname;
        } catch {
          website = urlInd.value;
        }
      }

      const upis = c.indicators.filter((i) => i.type === "upi_id");
      const ext = parseExtendedIndicators(c.complaint.narrative);

      for (const upi of upis) {
        const key = upi.value.toLowerCase();
        const flags: { label: string; explanation: string }[] = [];
        const occurrences = freqMap.get(key) || 1;
        if (occurrences >= 2) {
          flags.push({
            label: `Shared across ${occurrences} complaints`,
            explanation:
              "This UPI identifier appears in multiple complaint narratives in the current session. Investigate for potential linkage (lead only).",
          });
        }
        if (DEMO_BLACKLIST_UPIS.has(key) && c.origin === "demo_synthetic") {
          flags.push({
            label: "Seed blacklist match",
            explanation:
              "Matched against local demonstration blacklist seeded in scripts/seed_db.py.",
          });
        }
        if (/qr\s*code/i.test(c.complaint.narrative)) {
          flags.push({
            label: "UPI QR reported in complaint",
            explanation:
              "Complaint narrative explicitly mentions an embedded QR code payment request.",
          });
        }

        list.push({
          id: `${c.complaint.id}-${key}`,
          complaintId: c.complaint.id,
          website,
          method: /qr\s*code/i.test(c.complaint.narrative) ? "QR / UPI (Reported)" : "UPI",
          identifier: upi.value,
          redFlags: flags,
          paymentRisk: c.risk.payment_risk,
          status: c.verification_status,
          amountInr: c.complaint.amount_inr ?? null,
          narrative: c.complaint.narrative,
          timestamp: c.complaint.reported_at || c.processed_at,
          isDemo: c.origin === "demo_synthetic",
        });
      }

      for (const crypto of ext.crypto) {
        list.push({
          id: `${c.complaint.id}-${crypto}`,
          complaintId: c.complaint.id,
          website,
          method: "Crypto",
          identifier: crypto,
          redFlags: [
            {
              label: "Crypto wallet address detected",
              explanation: "Parsed client-side from complaint narrative text.",
            },
          ],
          paymentRisk: c.risk.payment_risk,
          status: c.verification_status,
          amountInr: c.complaint.amount_inr ?? null,
          narrative: c.complaint.narrative,
          timestamp: c.complaint.reported_at || c.processed_at,
          isDemo: c.origin === "demo_synthetic",
        });
      }
    }

    return list;
  }, [complaints]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return records;
    return records.filter(
      (r) =>
        r.identifier.toLowerCase().includes(q) ||
        r.website.toLowerCase().includes(q) ||
        r.complaintId.toLowerCase().includes(q)
    );
  }, [records, search]);

  return (
    <div className="space-y-4">

      <div className="mb-5 flex items-start gap-2.5 rounded-xl border border-status-info-border bg-status-info-bg px-4 py-2.5 text-xs text-status-info">
        <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        <span>
          Displays <strong>publicly reported payment identifiers only</strong> extracted from
          complaint data. TraceGrid does not access bank accounts, initiate payments, or trace
          private UPI transactions.
        </span>
      </div>

      <section className="tg-card overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-hairline px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-sm font-semibold text-navy">
              Payment Analysis Records ({filtered.length})
            </h2>
            <p className="text-xs text-ink-secondary">
              Click View Details to inspect source narrative, red-flag explanations and human
              verification controls.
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
              placeholder="Search UPI ID, domain, complaint..."
              aria-label="Search payment identifiers"
              className="tg-input py-1.5 pl-8 text-xs"
            />
          </div>
        </div>

        {filtered.length === 0 ? (
          <div className="px-6 py-12 text-center">
            <CreditCard className="mx-auto h-9 w-9 text-ink-muted" aria-hidden="true" />
            <p className="mt-2 text-sm font-medium text-ink">No payment identifiers available</p>
            <p className="mt-1 text-xs text-ink-secondary">
              Upload complaints containing UPI IDs or crypto addresses, or load demonstration data.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full divide-y divide-hairline">
              <thead className="bg-slate-50">
                <tr>
                  <th className="tg-th">Website</th>
                  <th className="tg-th">Method</th>
                  <th className="tg-th">Payment Identifier</th>
                  <th className="tg-th">Detected Red Flags</th>
                  <th className="tg-th">Backend Risk %</th>
                  <th className="tg-th">Human Verification</th>
                  <th className="tg-th text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline bg-surface">
                {filtered.map((rec) => (
                  <tr key={rec.id} className="hover:bg-slate-50">
                    <td className="tg-td font-mono text-xs text-navy">
                      {rec.website !== "Not specified" ? (
                        <Link
                          href={`/investigate?url=${encodeURIComponent(`https://${rec.website}`)}`}
                          className="text-brand hover:underline"
                        >
                          {rec.website}
                        </Link>
                      ) : (
                        <span className="text-ink-muted">—</span>
                      )}
                    </td>
                    <td className="tg-td whitespace-nowrap">
                      <StatusBadge label={rec.method} tone="info" />
                    </td>
                    <td className="tg-td">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-xs font-medium text-navy break-all">
                          {rec.identifier}
                        </span>
                        <CopyButton text={rec.identifier} />
                      </div>
                      <div className="mt-0.5 text-[11px] text-ink-secondary">
                        Ref: {rec.complaintId}
                      </div>
                    </td>
                    <td className="tg-td text-xs">
                      {rec.redFlags.length > 0 ? (
                        <div className="flex flex-wrap gap-1">
                          {rec.redFlags.map((rf, i) => (
                            <StatusBadge key={i} label={rf.label} tone="warning" icon="warn" />
                          ))}
                        </div>
                      ) : (
                        <span className="text-ink-muted">No automated flags</span>
                      )}
                    </td>
                    <td className="tg-td whitespace-nowrap font-mono text-xs text-ink">
                      {rec.paymentRisk}%
                    </td>
                    <td className="tg-td">
                      <VerifyBadge status={rec.status} />
                    </td>
                    <td className="tg-td text-right">
                      <button
                        type="button"
                        onClick={() => setSelected(rec)}
                        className="inline-flex items-center gap-1 rounded border border-hairline bg-surface px-2.5 py-1 text-xs font-medium text-navy hover:bg-slate-50"
                      >
                        <Eye className="h-3 w-3" aria-hidden="true" />
                        Details
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Details drawer */}
      {selected && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-slate-900/40"
          role="dialog"
          aria-modal="true"
        >
          <div className="flex h-full w-full max-w-2xl flex-col bg-surface shadow-elevated">
            <div className="flex items-center justify-between border-b border-hairline px-6 py-4">
              <div>
                <h2 className="font-mono text-base font-semibold text-navy">
                  {selected.identifier}
                </h2>
                <p className="text-xs text-ink-secondary">
                  {selected.method} • Reported in {selected.complaintId}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelected(null)}
                className="rounded-lg p-1.5 text-ink-secondary hover:bg-slate-100"
                aria-label="Close payment details"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="flex-1 space-y-5 overflow-y-auto p-6">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <RiskGauge score={selected.paymentRisk} label="Backend Payment Risk Score" />
                <div className="rounded-xl border border-hairline bg-canvas p-4 text-xs">
                  <div className="text-ink-secondary">Source & Timestamp</div>
                  <div className="mt-1 font-medium text-navy">{selected.website}</div>
                  <div className="mt-1 text-ink-secondary">
                    {new Date(selected.timestamp).toLocaleString("en-IN")}
                  </div>
                  {selected.amountInr != null && (
                    <div className="mt-2 font-semibold text-navy">
                      Reported Amount: ₹{selected.amountInr.toLocaleString("en-IN")}
                    </div>
                  )}
                </div>
              </div>

              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-ink-secondary">
                  Red-Flag Explanations
                </h3>
                {selected.redFlags.length === 0 ? (
                  <p className="mt-1 text-xs text-ink-secondary">
                    No red flags recorded by automated checks for this identifier.
                  </p>
                ) : (
                  <ul className="mt-2 space-y-2">
                    {selected.redFlags.map((rf, idx) => (
                      <li
                        key={idx}
                        className="rounded-xl border border-status-warning-border bg-status-warning-bg p-3 text-xs"
                      >
                        <div className="font-semibold text-status-warning">{rf.label}</div>
                        <p className="mt-0.5 text-ink">{rf.explanation}</p>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-ink-secondary">
                  Source Complaint Narrative
                </h3>
                <p className="mt-1.5 rounded-xl border border-hairline bg-canvas p-3 text-xs leading-relaxed text-ink">
                  {selected.narrative}
                </p>
              </div>

              <ReviewPanel
                targetId={selected.complaintId}
                currentStatus={selected.status}
                aiFinding={`${selected.method} identifier ${selected.identifier}`}
                aiReason="Payment record extracted from reported complaint narrative."
                sourceLabel={selected.isDemo ? "Demo seed complaint" : "Live API upload"}
                onSaved={(status) => setSelected((prev) => (prev ? { ...prev, status } : null))}
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
