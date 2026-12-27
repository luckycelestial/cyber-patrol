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

export function VerifyBadge({ status }: { status: VerificationStatus }) {
  const cfg = MAP[status] ?? MAP.pending;
  return <StatusBadge label={cfg.label} tone={cfg.tone} icon={cfg.icon} />;
}
