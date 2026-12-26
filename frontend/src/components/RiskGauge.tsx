interface RiskGaugeProps {
  score: number;
  label?: string;
}

export function RiskGauge({ score, label = "Overall Risk" }: RiskGaugeProps) {
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
      <div className="text-sm text-slate-400">{label}</div>
      <div className="text-3xl font-bold">{score}%</div>
    </div>
  );
}
