interface RiskGaugeProps {
  score: number;
  label?: string;
}

export function RiskGauge({ score, label = "Overall Risk" }: RiskGaugeProps) {
  const clamped = Math.max(0, Math.min(100, Number.isFinite(score) ? score : 0));
  const barColor =
    clamped >= 80
      ? "bg-red-500"
      : clamped >= 60
      ? "bg-orange-500"
      : clamped >= 30
      ? "bg-amber-400"
      : "bg-emerald-500";

  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
      <div className="text-sm text-slate-400">{label}</div>
      <div className="text-3xl font-bold mt-1">{clamped.toFixed(1)}%</div>
      <div className="mt-3 h-2 w-full rounded-full bg-slate-800 overflow-hidden">
        <div
          className={`h-full rounded-full transition-all ${barColor}`}
          style={{ width: `${clamped}%` }}
        />
      </div>
    </div>
  );
}
