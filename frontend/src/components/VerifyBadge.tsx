import type { VerificationStatus } from "@/lib/api";

const STATUS_STYLES: Record<VerificationStatus, string> = {
  pending: "bg-amber-950 text-amber-300 border border-amber-800",
  verified_fraud: "bg-red-950 text-red-300 border border-red-800",
  false_positive: "bg-emerald-950 text-emerald-300 border border-emerald-800",
  needs_review: "bg-sky-950 text-sky-300 border border-sky-800",
};

export function VerifyBadge({ status }: { status: VerificationStatus }) {
  const style = STATUS_STYLES[status] || "bg-slate-800 text-slate-200 border border-slate-700";
  return (
    <span className={`inline-block rounded-full px-3 py-1 text-xs font-medium uppercase ${style}`}>
      {status.replace("_", " ")}
    </span>
  );
}
