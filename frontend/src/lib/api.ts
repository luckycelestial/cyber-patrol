export type IndicatorType = "url" | "domain" | "upi_id" | "phone" | "email" | "crypto";

export type VerificationStatus = "pending" | "verified_fraud" | "false_positive" | "needs_review";

export interface Indicator {
  type: IndicatorType;
  value: string;
  confidence: number;
  source: string;
  metadata?: Record<string, unknown>;
}

export interface Complaint {
  id: string;
  source: string;
  narrative: string;
  reported_at?: string;
  amount_inr?: number;
  indicators?: Indicator[];
}

export interface RiskProfile {
  target_id: string;
  overall_risk: number;
  payment_risk: number;
  fraud_type: string;
  explanation: string;
  red_flags: string[];
  status: VerificationStatus;
}

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export async function ingestComplaint(complaint: Complaint) {
  const res = await fetch(`${API_BASE}/api/upload/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(complaint),
  });
  if (!res.ok) throw new Error("Failed to ingest complaint");
  return res.json();
}

export async function fetchClusters() {
  const res = await fetch(`${API_BASE}/api/clusters/`);
  if (!res.ok) throw new Error("Failed to fetch clusters");
  return res.json();
}
