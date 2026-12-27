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
  red_flags: string[];
  status: VerificationStatus;
}

export interface InvestigationSummary {
  complaint_id: string;
  source: string;
  narrative: string;
  reported_at: string;
  amount_inr: number | null;
  overall_risk: number;
  payment_risk: number;
  fraud_type: string;
  explanation: string;
  red_flags: string[];
  status: VerificationStatus;
  analyst_notes: string;
  assessed_at: string | null;
  indicator_count: number;
}

export interface InvestigationDetail extends TriageResponse {
  source: string;
  narrative: string;
  reported_at: string;
  amount_inr: number | null;
  analyst_notes: string;
  assessed_at: string | null;
  verified_at: string | null;
}

export interface ClusterNode {
  id: string;
  label: string;
  fraud_type: string;
  overall_risk: number;
  status: VerificationStatus;
  indicator_count: number;
}

export interface ClusterEdge {
  source: string;
  target: string;
  weight: number;
  shared_indicators: Array<{ indicator_type: string; indicator_value: string }>;
  reason: string;
}

export interface ClusterGroup {
  cluster_id: string;
  member_ids: string[];
  size: number;
  shared_indicators: string[];
}

export interface ClustersResponse {
  nodes: ClusterNode[];
  edges: ClusterEdge[];
  clusters: ClusterGroup[];
  summary: {
    total_nodes: number;
    total_edges: number;
    total_clusters: number;
  };
}

export interface ScoringConfig {
  weights: Record<string, number>;
  thresholds: Record<string, number>;
}

export interface SystemStatus {
  api_version: string;
  offline_replay_mode: boolean;
  orchestration_mode: string;
  classifier_mode: string;
  llm_integration_active: boolean;
  langgraph_active: boolean;
  qr_decoder_active: boolean;
  domain_enrichment_active: boolean;
  notice_output_format: string;
  auto_dispatch_enabled: boolean;
}

export interface MonitorAlert {
  id: number;
  target_id: string;
  alert_type: string;
  details: string;
  detected_at: string;
}

export interface NoticeResponse {
  notice_id: string;
  target_id: string;
  status: string;
  file_path: string;
  disclaimer: string;
}

const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/+$/, "");

async function readErrorDetail(res: Response, fallback: string): Promise<string> {
  try {
    const data = await res.json();
    if (typeof data?.detail === "string") return data.detail;
  } catch {
    // ignore non-JSON error bodies
  }
  return `${fallback} (HTTP ${res.status})`;
}

export async function ingestComplaint(complaint: Complaint): Promise<TriageResponse> {
  const res = await fetch(`${API_BASE}/api/upload/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(complaint),
  });
  if (!res.ok) throw new Error(await readErrorDetail(res, "Failed to ingest complaint"));
  return res.json();
}

export async function fetchInvestigations(limit = 50): Promise<{ investigations: InvestigationSummary[]; count: number }> {
  const res = await fetch(`${API_BASE}/api/upload/?limit=${limit}`, { cache: "no-store" });
  if (!res.ok) throw new Error(await readErrorDetail(res, "Failed to load investigations"));
  return res.json();
}

export async function fetchInvestigation(complaintId: string): Promise<InvestigationDetail> {
  const res = await fetch(`${API_BASE}/api/upload/${encodeURIComponent(complaintId)}`, { cache: "no-store" });
  if (!res.ok) throw new Error(await readErrorDetail(res, "Failed to load investigation details"));
  return res.json();
}

export async function submitVerification(payload: {
  target_id: string;
  status: VerificationStatus;
  analyst_notes: string;
}): Promise<{ target_id: string; status: VerificationStatus; analyst_notes: string; updated_at: string }> {
  const res = await fetch(`${API_BASE}/api/verify/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await readErrorDetail(res, "Failed to update verification status"));
  return res.json();
}

export async function createNoticeDraft(payload: {
  notice_id: string;
  target_id: string;
  section?: string;
  recipient: string;
  evidence_hash: string;
}): Promise<NoticeResponse> {
  const res = await fetch(`${API_BASE}/api/notices/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await readErrorDetail(res, "Failed to create draft notice"));
  return res.json();
}

export async function fetchClusters(): Promise<ClustersResponse> {
  const res = await fetch(`${API_BASE}/api/clusters/`, { cache: "no-store" });
  if (!res.ok) throw new Error(await readErrorDetail(res, "Failed to fetch clusters"));
  return res.json();
}

export async function fetchScoringConfig(): Promise<ScoringConfig> {
  const res = await fetch(`${API_BASE}/api/config/scoring`, { cache: "no-store" });
  if (!res.ok) throw new Error(await readErrorDetail(res, "Failed to fetch scoring config"));
  return res.json();
}

export async function fetchSystemStatus(): Promise<SystemStatus> {
  const res = await fetch(`${API_BASE}/api/config/status`, { cache: "no-store" });
  if (!res.ok) throw new Error(await readErrorDetail(res, "Failed to fetch system status"));
  return res.json();
}

export async function fetchAlerts(limit = 20): Promise<{ alerts: MonitorAlert[] }> {
  const res = await fetch(`${API_BASE}/api/monitor/alerts?limit=${limit}`, { cache: "no-store" });
  if (!res.ok) throw new Error(await readErrorDetail(res, "Failed to fetch monitor alerts"));
  return res.json();
}

export async function triggerRescan(): Promise<{ rescanned: number; results: Array<Record<string, unknown>> }> {
  const res = await fetch(`${API_BASE}/api/monitor/rescan`, { method: "POST" });
  if (!res.ok) throw new Error(await readErrorDetail(res, "Failed to trigger monitor rescan"));
  return res.json();
}
