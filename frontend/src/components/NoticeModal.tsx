interface NoticeModalProps {
  targetId: string;
  open: boolean;
}

export function NoticeModal({ targetId, open }: NoticeModalProps) {
  if (!open) return null;
  return (
    <div className="rounded-lg border border-slate-700 bg-slate-900 p-6">
      <h2 className="text-lg font-semibold">Section 79(3)(b) Notice — {targetId}</h2>
    </div>
  );
}
