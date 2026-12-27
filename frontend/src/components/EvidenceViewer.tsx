import { Database } from "lucide-react";
import { CopyButton } from "./CopyButton";

interface EvidenceViewerProps {
  targetId: string;
  manifestHash?: string;
  sourceLabel?: string;
}

export function EvidenceViewer({
  targetId,
  manifestHash,
  sourceLabel = "Backend hash not yet generated",
}: EvidenceViewerProps) {
  return (
    <div className="rounded-[14px] border border-hairline bg-surface p-5 shadow-card">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Database className="h-4 w-4 text-navy" aria-hidden="true" />
          <div className="text-sm font-semibold text-ink">Evidence: {targetId}</div>
        </div>
        {manifestHash && <CopyButton text={manifestHash} label="Copy hash" />}
      </div>
      <div className="mt-2.5 rounded-xl border border-hairline bg-canvas px-3 py-2 font-mono text-xs text-ink-secondary break-all">
        SHA-256: {manifestHash || sourceLabel}
      </div>
    </div>
  );
}
