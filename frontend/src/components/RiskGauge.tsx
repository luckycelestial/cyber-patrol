interface RiskGaugeProps {
  score: number;
  label?: string;
}

export function RiskGauge({ score, label = "Overall Risk" }: RiskGaugeProps) {
  const clamped = Math.max(0, Math.min(100, Number.isFinite(score) ? score : 0));
  const barColor =
    clamped >= 80
      ? "bg-status-critical"
      : clamped >= 60
      ? "bg-status-warning"
      : clamped >= 30
      ? "bg-brand"
      : "bg-status-success";
  const levelLabel =
    clamped >= 80 ? "Critical" : clamped >= 60 ? "High" : clamped >= 30 ? "Medium" : "Low";

  return (
    <div className="rounded-xl border border-hairline bg-surface p-5 shadow-card">
      <div className="flex items-center justify-between gap-2 text-xs font-medium text-ink-secondary">
        <span>{label}</span>
        <span className="text-ink">{levelLabel}</span>
      </div>
      <div className="mt-1.5 flex items-baseline gap-1">
        <span className="text-2xl font-bold text-ink">{clamped}</span>
        <span className="text-sm text-ink-secondary">%</span>
      </div>
      <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-slate-100">
        <div className={`h-full transition-all ${barColor}`} style={{ width: `${clamped}%` }} />
      </div>
    </div>
  );
}
