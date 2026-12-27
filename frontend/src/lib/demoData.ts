import type { Complaint, Indicator, VerificationStatus } from "./api";

export type DataOrigin = "live_api" | "demo_synthetic";

export interface ProcessedComplaint {
  complaint: Complaint;
  indicators: Indicator[];
  classification: {
    fraud_type: string;
    explanation: string;
  };
  risk: {
    overall_risk: number;
    payment_risk: number;
  };
  processed_at: string;
  origin: DataOrigin;
  verification_status: VerificationStatus;
  analyst_notes?: string;
  verified_at?: string;
}

export interface GeneratedNoticeRecord {
  notice_id: string;
  target_id: string;
  report_type: string;
  section: string;
  recipient: string;
  evidence_hash: string;
  file_path: string;
  generated_at: string;
  status: "Draft — Pending Human Approval";
}

export interface WebsiteInvestigationSample {
  url: string;
  final_url: string;
  domain: string;
  title: string;
  category: string;
  availability: "online" | "dns_failure" | "offline_replay" | "unknown";
  http_status: number | null;
  redirect_chain: string[];
  failure_reason?: string;
  risk_level: "High" | "Medium" | "Low" | "Unknown";
  cloaking_detected: boolean;
  blacklist_status: "Confirmed Match" | "Reported" | "Suspected" | "Not Found" | "Unknown";
  blacklist_source: string;
  related_complaint_ids: string[];
  payment_identifiers: string[];
  red_flags: string[];
  notes: string;
  origin: DataOrigin;
  inspected_at: string;
}

/**
 * Helper to extract extra client-visible handle types (social, email, domains)
 * strictly from the complaint narrative for UI categorization.
 * Always labelled as client-side display parsing (not backend-returned).
 */
export function parseExtendedIndicators(text: string): {
  domains: string[];
  telegram: string[];
  instagram: string[];
  facebook: string[];
  whatsapp: string[];
  emails: string[];
  crypto: string[];
} {
  const domains = new Set<string>();
  const urlMatches = text.match(/https?:\/\/[^\s<>"',)]+/gi) || [];
  for (const u of urlMatches) {
    try {
      const host = new URL(u).hostname.toLowerCase();
      if (host) domains.add(host);
    } catch {
      // ignore malformed URL
    }
  }

  const emails = Array.from(
    new Set(text.match(/\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b/g) || [])
  );

  const telegram = new Set<string>();
  const tgUrlMatches = text.match(/(?:https?:\/\/)?(?:t\.me|telegram\.me)\/[a-zA-Z0-9_]+/gi) || [];
  tgUrlMatches.forEach((m) => telegram.add(m));
  if (/telegram/i.test(text)) {
    const handles = text.match(/(?<![a-zA-Z0-9._%+-])@[a-zA-Z][a-zA-Z0-9_]{3,}/g) || [];
    handles.forEach((h) => telegram.add(h));
  }

  const instagram = Array.from(
    new Set(text.match(/(?:https?:\/\/)?(?:www\.)?instagram\.com\/[a-zA-Z0-9_.]+/gi) || [])
  );
  const facebook = Array.from(
    new Set(text.match(/(?:https?:\/\/)?(?:www\.)?facebook\.com\/[a-zA-Z0-9_.]+/gi) || [])
  );
  const whatsapp = Array.from(
    new Set(text.match(/(?:https?:\/\/)?(?:wa\.me|chat\.whatsapp\.com)\/[a-zA-Z0-9_+]+/gi) || [])
  );

  const crypto = Array.from(
    new Set([
      ...(text.match(/\b0x[a-fA-F0-9]{40}\b/g) || []),
      ...(text.match(/\bT[A-Za-z1-9]{33}\b/g) || []),
    ])
  );

  return {
    domains: Array.from(domains),
    telegram: Array.from(telegram),
    instagram,
    facebook,
    whatsapp,
    emails,
    crypto,
  };
}

/**
 * Synthetic website metadata snapshots mirroring repository data/seed/cached_snapshots
 * and scripts/seed_db.py blacklist entries. Displayed ONLY for matching domains.
 */
export const DEMO_WEBSITE_SNAPSHOTS: Record<string, WebsiteInvestigationSample> = {
  "sbi-kyc-update.xyz": {
    url: "https://sbi-kyc-update.xyz",
    final_url: "https://sbi-kyc-update.xyz",
    domain: "sbi-kyc-update.xyz",
    title: "SBI Online KYC Update (Cached Demo Snapshot)",
    category: "Suspected KYC Phishing",
    availability: "offline_replay",
    http_status: 200,
    redirect_chain: ["https://sbi-kyc-update.xyz"],
    risk_level: "High",
    cloaking_detected: false,
    blacklist_status: "Confirmed Match",
    blacklist_source: "Local Seed Blacklist (data/seed/mock_blacklist.json & seed_db.py)",
    related_complaint_ids: ["NCRP-2026-1001"],
    payment_identifiers: ["sbikyc.verify@okaxis"],
    red_flags: ["Seed blacklist match", "Suspicious TLD (.xyz)", "Brand impersonation narrative"],
    notes: "Demonstration metadata derived from repository seed records. Live WHOIS/SSL/screenshot API is not exposed by the current backend.",
    origin: "demo_synthetic",
    inspected_at: "2026-12-20T09:20:00Z",
  },
  "hdfc-netbannking-verify.in": {
    url: "https://hdfc-netbannking-verify.in",
    final_url: "https://hdfc-netbannking-verify.in",
    domain: "hdfc-netbannking-verify.in",
    title: "HDFC NetBanking Verification (Cached Demo Snapshot)",
    category: "Suspected Typosquat Phishing",
    availability: "offline_replay",
    http_status: 200,
    redirect_chain: ["https://hdfc-netbannking-verify.in"],
    risk_level: "High",
    cloaking_detected: false,
    blacklist_status: "Reported",
    blacklist_source: "NCRP Demo Seed Complaint",
    related_complaint_ids: ["NCRP-2026-1002"],
    payment_identifiers: ["hdfc.helpdesk@ybl"],
    red_flags: ["Typosquatting ('netbannking')", "OTP harvesting reported"],
    notes: "Demonstration metadata derived from repository seed records. Live WHOIS/SSL/screenshot API is not exposed by the current backend.",
    origin: "demo_synthetic",
    inspected_at: "2026-12-20T11:45:00Z",
  },
  "expired-loan-portal-9912.invalid": {
    url: "https://expired-loan-portal-9912.invalid",
    final_url: "https://expired-loan-portal-9912.invalid",
    domain: "expired-loan-portal-9912.invalid",
    title: "Unreachable Domain",
    category: "Unreachable / Loan Complaint",
    availability: "dns_failure",
    http_status: null,
    redirect_chain: ["https://expired-loan-portal-9912.invalid"],
    failure_reason: "DNS_FAILURE — Domain does not resolve (.invalid test domain)",
    risk_level: "Unknown",
    cloaking_detected: false,
    blacklist_status: "Unknown",
    blacklist_source: "Not found in seed blacklist",
    related_complaint_ids: ["NCRP-2026-1003"],
    payment_identifiers: [],
    red_flags: [],
    notes: "Missing or unreachable domain data is NOT proof of maliciousness. Recorded as DNS_FAILURE per system seed scenario.",
    origin: "demo_synthetic",
    inspected_at: "2026-12-21T08:10:00Z",
  },
  "zerodha-pro-returns.top": {
    url: "https://zerodha-pro-returns.top",
    final_url: "https://zerodha-pro-returns.top",
    domain: "zerodha-pro-returns.top",
    title: "Pro Returns Trading Desk (Cached Demo Snapshot)",
    category: "Suspected Investment Fraud",
    availability: "offline_replay",
    http_status: 200,
    redirect_chain: ["https://zerodha-pro-returns.top"],
    risk_level: "High",
    cloaking_detected: false,
    blacklist_status: "Suspected",
    blacklist_source: "Shared UPI Identifier Cross-Reference (Demo Seed)",
    related_complaint_ids: ["NCRP-2026-1004", "NCRP-2026-1006", "NCRP-2026-1007"],
    payment_identifiers: ["rahulkumar98@ybl"],
    red_flags: ["Shared UPI identifier across complaints", "Guaranteed-return language"],
    notes: "A shared payment identifier is an investigative lead only, not conclusive proof of common ownership.",
    origin: "demo_synthetic",
    inspected_at: "2026-12-21T14:30:00Z",
  },
  "quick-rewards-blog.online": {
    url: "https://quick-rewards-blog.online",
    final_url: "https://quick-rewards-blog.online",
    domain: "quick-rewards-blog.online",
    title: "Lifestyle Blog / Mobile Reward Phish (Cached Demo Snapshot)",
    category: "Suspected Cloaked Phishing",
    availability: "offline_replay",
    http_status: 200,
    redirect_chain: ["https://quick-rewards-blog.online"],
    risk_level: "High",
    cloaking_detected: true,
    blacklist_status: "Reported",
    blacklist_source: "NCRP Demo Seed Complaint",
    related_complaint_ids: ["NCRP-2026-1005"],
    payment_identifiers: ["rewards.claim@okicici"],
    red_flags: ["Desktop vs mobile cloaking reported in seed case", "Reward-point lure"],
    notes: "Dual-profile comparison metadata mirrors repository cached_snapshots scenario.",
    origin: "demo_synthetic",
    inspected_at: "2026-12-22T10:15:00Z",
  },
  "vip-crypto-doubler.vip": {
    url: "https://vip-crypto-doubler.vip",
    final_url: "https://vip-crypto-doubler.vip",
    domain: "vip-crypto-doubler.vip",
    title: "VIP Crypto Doubler (Cached Demo Snapshot)",
    category: "Suspected Crypto Scam",
    availability: "offline_replay",
    http_status: 200,
    redirect_chain: ["https://vip-crypto-doubler.vip"],
    risk_level: "High",
    cloaking_detected: false,
    blacklist_status: "Confirmed Match",
    blacklist_source: "Local Seed Blacklist (seed_db.py)",
    related_complaint_ids: ["NCRP-2026-1006", "NCRP-2026-1007"],
    payment_identifiers: ["rahulkumar98@ybl"],
    red_flags: ["Seed blacklist match", "Shared UPI & Telegram handle in seed narratives"],
    notes: "Demonstration metadata derived from repository seed records.",
    origin: "demo_synthetic",
    inspected_at: "2026-12-22T16:50:00Z",
  },
  "instant-usdt-bonus.vip": {
    url: "https://instant-usdt-bonus.vip",
    final_url: "https://instant-usdt-bonus.vip",
    domain: "instant-usdt-bonus.vip",
    title: "Instant USDT Bonus (Cached Demo Snapshot)",
    category: "Suspected Crypto Scam",
    availability: "offline_replay",
    http_status: 200,
    redirect_chain: ["https://instant-usdt-bonus.vip"],
    risk_level: "High",
    cloaking_detected: false,
    blacklist_status: "Confirmed Match",
    blacklist_source: "Local Seed Blacklist (seed_db.py)",
    related_complaint_ids: ["NCRP-2026-1007", "NCRP-2026-1006"],
    payment_identifiers: ["rahulkumar98@ybl"],
    red_flags: ["Seed blacklist match", "Shared UPI identifier (rahulkumar98@ybl)"],
    notes: "Demonstration metadata derived from repository seed records.",
    origin: "demo_synthetic",
    inspected_at: "2026-12-23T12:35:00Z",
  },
  "indiapost-parcel-duty.in": {
    url: "https://indiapost-parcel-duty.in",
    final_url: "https://indiapost-parcel-duty.in",
    domain: "indiapost-parcel-duty.in",
    title: "India Post Parcel Clearance (Cached Demo Snapshot)",
    category: "Suspected Parcel Fee Scam",
    availability: "offline_replay",
    http_status: 200,
    redirect_chain: ["https://indiapost-parcel-duty.in"],
    risk_level: "Medium",
    cloaking_detected: false,
    blacklist_status: "Reported",
    blacklist_source: "NCRP Demo Seed Complaint",
    related_complaint_ids: ["NCRP-2026-1008"],
    payment_identifiers: ["customs.clear@paytm"],
    red_flags: ["Small-value fee lure", "Unofficial domain claiming postal service"],
    notes: "Demonstration metadata derived from repository seed records.",
    origin: "demo_synthetic",
    inspected_at: "2026-12-24T09:55:00Z",
  },
  "www.onlinesbi.sbi": {
    url: "https://www.onlinesbi.sbi",
    final_url: "https://www.onlinesbi.sbi",
    domain: "www.onlinesbi.sbi",
    title: "State Bank of India — Official Portal (False Positive Check)",
    category: "Legitimate Official Portal (Benign Check)",
    availability: "offline_replay",
    http_status: 200,
    redirect_chain: ["https://www.onlinesbi.sbi"],
    risk_level: "Low",
    cloaking_detected: false,
    blacklist_status: "Not Found",
    blacklist_source: "Not listed in seed blacklist",
    related_complaint_ids: ["NCRP-2026-1009"],
    payment_identifiers: [],
    red_flags: [],
    notes: "Included in seed dataset as a benign / false-positive verification test case.",
    origin: "demo_synthetic",
    inspected_at: "2026-12-25T13:20:00Z",
  },
};

export const DEMO_BLACKLIST_DOMAINS = new Set([
  "sbi-kyc-update.xyz",
  "vip-crypto-doubler.vip",
  "instant-usdt-bonus.vip",
]);

export const DEMO_BLACKLIST_UPIS = new Set([
  "rahulkumar98@ybl",
  "sbikyc.verify@okaxis",
]);
