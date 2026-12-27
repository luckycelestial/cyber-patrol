import { AlertTriangle, CheckCircle2 } from "lucide-react";

interface CloakingDiffProps {
  cloakingDetected: boolean;
  desktopNote?: string;
  mobileNote?: string;
}

export function CloakingDiff({
  cloakingDetected,
  desktopNote = "Desktop profile (1366×768)",
  mobileNote = "Mobile profile (390×844)",
}: CloakingDiffProps) {
  return (
    <div
      className={`rounded-xl border p-4 ${
        cloakingDetected
          ? "border-status-warning-border bg-status-warning-bg"
          : "border-status-success-border bg-status-success-bg"
      }`}
    >
      <div className="flex items-center gap-2 text-sm font-semibold">
        {cloakingDetected ? (
          <>
            <AlertTriangle className="h-4 w-4 text-status-warning" aria-hidden="true" />
            <span className="text-status-warning">Cloaking Mismatch Detected</span>
          </>
        ) : (
          <>
            <CheckCircle2 className="h-4 w-4 text-status-success" aria-hidden="true" />
            <span className="text-status-success">Desktop & Mobile Responses Consistent</span>
          </>
        )}
      </div>
      <p className="mt-1 text-xs text-ink-secondary">
        Comparison scope: {desktopNote} vs {mobileNote}.
      </p>
    </div>
  );
}
