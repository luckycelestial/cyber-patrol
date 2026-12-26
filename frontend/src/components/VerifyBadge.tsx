import type { VerificationStatus } from "@/lib/api";

export function VerifyBadge({ status }: { status: VerificationStatus }) {
  return (
    <span className="inline-block rounded-full bg-slate-800 px-3 py-1 text-xs font-medium uppercase">
      {status}
    </span>
  );
}
