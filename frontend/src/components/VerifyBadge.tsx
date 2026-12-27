"use client";

import type { VerificationStatus } from "@/lib/api";
import { StatusBadge } from "./StatusBadge";

const MAP: Record<
  VerificationStatus,
  { label: string; tone: "neutral" | "critical" | "success" | "warning"; icon: "clock" | "alert" | "check" | "warn" }
> = {
  pending: { label: "Pending Review", tone: "neutral", icon: "clock" },
  verified_fraud: { label: "Confirmed", tone: "critical", icon: "alert" },
  false_positive: { label: "Benign / False Positive", tone: "success", icon: "check" },
  needs_review: { label: "Requires Examination", tone: "warning", icon: "warn" },
};

const STATUS_STYLES: Record<VerificationStatus, string> = {
  pending: "bg-amber-950 text-amber-300 border border-amber-800",
  verified_fraud: "bg-red-950 text-red-300 border border-red-800",
  false_positive: "bg-emerald-950 text-emerald-300 border border-emerald-800",
  needs_review: "bg-sky-950 text-sky-300 border border-sky-800",
};

export function VerifyBadge({ status }: { status: VerificationStatus }) {
<<<<<<< HEAD
  const style = STATUS_STYLES[status] || "bg-slate-800 text-slate-200 border border-slate-700";
  return (
    <span className={`inline-block rounded-full px-3 py-1 text-xs font-medium uppercase ${style}`}>
      {status.replace("_", " ")}
    </span>
  );
=======
  const cfg = MAP[status] ?? MAP.pending;
  return <StatusBadge label={cfg.label} tone={cfg.tone} icon={cfg.icon} />;
>>>>>>> origin/ui-updates
}
