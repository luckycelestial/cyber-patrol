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
  amount_inr?: number | null;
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

export interface TriageResponse {
  complaint_id: string;
  indicators: Indicator[];
  classification: {
    fraud_type: string;
    explanation: string;
  };
  risk: {
    overall_risk: number;
    payment_risk: number;
  };
}

export interface ClusterNode {
  id: string;
  label?: string;
  type?: string;
  [key: string]: unknown;
}

export interface ClusterEdge {
  source: string;
  target: string;
  label?: string;
  [key: string]: unknown;
}

export interface ClustersResponse {
  nodes: ClusterNode[];
  edges: ClusterEdge[];
}

export interface VerifyRequest {
  target_id: string;
  status: VerificationStatus;
  analyst_notes?: string;
}

export interface VerifyResponse {
  target_id: string;
  status: VerificationStatus;
  updated_at: string;
}

export interface NoticeRequest {
  notice_id: string;
  target_id: string;
  section?: string;
  recipient: string;
  evidence_hash: string;
  generated_at?: string;
  file_path?: string | null;
}

export interface NoticeResponse {
  notice_id: string;
  file_path: string;
}

export interface ScoringConfig {
  weights: Record<string, number>;
  thresholds: {
    low: number;
    medium: number;
    high: number;
    [key: string]: number;
  };
}

export interface MonitorAlert {
  id: number;
  target_id: string;
  alert_type: string;
  details: string;
  detected_at: string;
}

export interface MonitorRescanResult {
  target_id: string;
  url: string;
  ip: string;
  status_code: number | null;
  blacklisted: boolean;
  alerts_emitted: { alert_type: string; details: string }[];
  checked_at: string;
}

export interface MonitorRescanResponse {
  rescanned: number;
  results: MonitorRescanResult[];
}

export const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

async function parseError(res: Response, fallback: string): Promise<string> {
  try {
    const data = await res.json();
    if (typeof data?.detail === "string") return data.detail;
    if (Array.isArray(data?.detail)) {
      return data.detail.map((d: { msg?: string }) => d.msg || "").filter(Boolean).join("; ") || fallback;
    }
  } catch {
    // ignore JSON parse errors
  }
  return `${fallback} (HTTP ${res.status})`;
}

export async function checkHealth(): Promise<{ status: string }> {
  const res = await fetch(`${API_BASE}/health`, { cache: "no-store" });
  if (!res.ok) throw new Error(await parseError(res, "Backend health check failed"));
  return res.json();
}

export async function ingestComplaint(complaint: Complaint): Promise<TriageResponse> {
  const res = await fetch(`${API_BASE}/api/upload/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(complaint),
  });
  if (!res.ok) throw new Error(await parseError(res, "Failed to ingest complaint"));
  return res.json();
}

export async function fetchClusters(): Promise<ClustersResponse> {
  const res = await fetch(`${API_BASE}/api/clusters/`, { cache: "no-store" });
  if (!res.ok) throw new Error(await parseError(res, "Failed to fetch clusters"));
  return res.json();
}

export async function verifyTarget(payload: VerifyRequest): Promise<VerifyResponse> {
  const res = await fetch(`${API_BASE}/api/verify/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseError(res, "Failed to record verification verdict"));
  return res.json();
}

export async function createNotice(notice: NoticeRequest): Promise<NoticeResponse> {
  const res = await fetch(`${API_BASE}/api/notices/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(notice),
  });
  if (!res.ok) throw new Error(await parseError(res, "Failed to generate draft notice"));
  return res.json();
}

export async function fetchScoringConfig(): Promise<ScoringConfig> {
  const res = await fetch(`${API_BASE}/api/config/scoring`, { cache: "no-store" });
  if (!res.ok) throw new Error(await parseError(res, "Failed to load scoring configuration"));
  return res.json();
}

export async function triggerMonitorRescan(): Promise<MonitorRescanResponse> {
  const res = await fetch(`${API_BASE}/api/monitor/rescan`, { method: "POST" });
  if (!res.ok) throw new Error(await parseError(res, "Failed to trigger monitoring re-scan"));
  return res.json();
}

export async function fetchMonitorAlerts(limit = 50): Promise<{ alerts: MonitorAlert[] }> {
  const res = await fetch(`${API_BASE}/api/monitor/alerts?limit=${encodeURIComponent(String(limit))}`, {
    cache: "no-store",
  });
  if (!res.ok) throw new Error(await parseError(res, "Failed to fetch monitoring alerts"));
  return res.json();
}
