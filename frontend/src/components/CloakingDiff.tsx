interface CloakingDiffProps {
  cloakingDetected: boolean;
}

export function CloakingDiff({ cloakingDetected }: CloakingDiffProps) {
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
      <span className="text-sm">
        Cloaking Status: {cloakingDetected ? "Mismatch Detected" : "Consistent"}
      </span>
    </div>
  );
}
