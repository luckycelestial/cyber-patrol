"use client";

import React from "react";
import { AlertTriangle, CheckCircle2, Clock, HelpCircle, ShieldAlert, Info } from "lucide-react";

type Tone = "success" | "warning" | "critical" | "info" | "neutral";

interface StatusBadgeProps {
  label: string;
  tone?: Tone;
  icon?: "check" | "warn" | "alert" | "clock" | "help" | "info";
}

const TONE_CLASSES: Record<Tone, string> = {
  success: "border-status-success-border bg-status-success-bg text-status-success",
  warning: "border-status-warning-border bg-status-warning-bg text-status-warning",
  critical: "border-status-critical-border bg-status-critical-bg text-status-critical",
  info: "border-status-info-border bg-status-info-bg text-status-info",
  neutral: "border-hairline bg-slate-100 text-ink-secondary",
};

export function StatusBadge({ label, tone = "neutral", icon }: StatusBadgeProps) {
  const Icon =
    icon === "check"
      ? CheckCircle2
      : icon === "warn"
      ? AlertTriangle
      : icon === "alert"
      ? ShieldAlert
      : icon === "clock"
      ? Clock
      : icon === "help"
      ? HelpCircle
      : icon === "info"
      ? Info
      : null;

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-0.5 text-xs font-medium whitespace-nowrap ${TONE_CLASSES[tone]}`}
    >
      {Icon && <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />}
      {label}
    </span>
  );
}

export function DataOriginBadge({ isDemo }: { isDemo: boolean }) {
  return isDemo ? (
    <span className="inline-flex items-center rounded-md border border-hairline bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-ink-secondary whitespace-nowrap">
      Demo Dataset
    </span>
  ) : (
    <StatusBadge label="LIVE API" tone="info" icon="check" />
  );
}
