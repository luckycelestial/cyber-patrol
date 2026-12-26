interface EvidenceViewerProps {
  targetId: string;
  manifestHash?: string;
}

export function EvidenceViewer({ targetId, manifestHash }: EvidenceViewerProps) {
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
      <div className="font-semibold">Evidence: {targetId}</div>
      <div className="text-xs text-slate-400 mt-1">SHA-256: {manifestHash || "pending"}</div>
    </div>
  );
}
