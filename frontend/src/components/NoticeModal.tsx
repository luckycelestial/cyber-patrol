import { X, FileText } from "lucide-react";

interface NoticeModalProps {
  targetId: string;
  open: boolean;
  onClose?: () => void;
  children?: React.ReactNode;
}

export function NoticeModal({ targetId, open, onClose, children }: NoticeModalProps) {
  if (!open) return null;
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
      role="dialog"
      aria-modal="true"
    >
      <div className="w-full max-w-xl rounded-[14px] border border-hairline bg-surface p-6 shadow-elevated">
        <div className="flex items-center justify-between border-b border-hairline pb-3">
          <div className="flex items-center gap-2">
            <FileText className="h-4 w-4 text-navy" aria-hidden="true" />
            <h2 className="text-base font-semibold text-ink">
              Draft Section 79(3)(b) Notice — {targetId}
            </h2>
          </div>
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg p-1.5 text-ink-secondary hover:bg-slate-100 hover:text-ink"
              aria-label="Close modal"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
        <div className="mt-4">{children}</div>
      </div>
    </div>
  );
}
