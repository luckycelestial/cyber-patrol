"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import * as XLSX from "xlsx";
import {
  checkHealth,
  fetchClusters,
  fetchMonitorAlerts,
  fetchScoringConfig,
  ingestComplaint,
  verifyTarget,
  type Complaint,
  type MonitorAlert,
  type MonitorRescanResult,
  type ScoringConfig,
  type VerificationStatus,
} from "./api";
import type {
  DataOrigin,
  GeneratedNoticeRecord,
  ProcessedComplaint,
} from "./demoData";
import type { Lang } from "./i18n";

const STORAGE_KEY = "tracegrid_session_v2";
const DEMO_CSV_URL = "/data/tracegrid_synthetic_demo_complaints.csv";

export type ConnectionState =
  | "connecting"
  | "connected"
  | "data_unavailable"
  | "failed";

export interface EndpointDiagnostics {
  health: "ok" | "fail" | "loading";
  scoring: "ok" | "fail" | "loading";
  clusters: "ok" | "empty" | "fail" | "loading";
  alerts: "ok" | "empty" | "fail" | "loading";
  alertsCount: number;
  clustersCount: number;
  lastCheckedAt: string | null;
  errorMessage: string | null;
}

interface PersistedState {
  complaints: ProcessedComplaint[];
  notices: GeneratedNoticeRecord[];
  lastRescanResults: MonitorRescanResult[];
  lastRescanAt: string | null;
  demoModeActive: boolean;
  lang: Lang;
}

interface TraceGridContextValue {
  complaints: ProcessedComplaint[];
  notices: GeneratedNoticeRecord[];
  monitorAlerts: MonitorAlert[];
  lastRescanResults: MonitorRescanResult[];
  lastRescanAt: string | null;
  scoringConfig: ScoringConfig | null;
  apiOnline: boolean | null;
  connectionState: ConnectionState;
  diagnostics: EndpointDiagnostics;
  initialLoading: boolean;
  demoModeActive: boolean;
  loadingDemo: boolean;
  lang: Lang;
  globalSearch: string;
  setGlobalSearch: (q: string) => void;
  setLang: (lang: Lang) => void;
  addProcessedComplaint: (item: ProcessedComplaint) => void;
  addNoticeRecord: (record: GeneratedNoticeRecord) => void;
  recordVerification: (targetId: string, status: VerificationStatus, notes: string) => Promise<void>;
  refreshBackendMeta: () => Promise<void>;
  setRescanResults: (results: MonitorRescanResult[], timestamp: string) => void;
  loadDemoDataset: () => Promise<{ loaded: number; mode: DataOrigin }>;
  clearSession: () => void;
}

const TraceGridContext = createContext<TraceGridContextValue | null>(null);

const INITIAL_DIAGNOSTICS: EndpointDiagnostics = {
  health: "loading",
  scoring: "loading",
  clusters: "loading",
  alerts: "loading",
  alertsCount: 0,
  clustersCount: 0,
  lastCheckedAt: null,
  errorMessage: null,
};

function safeReadStorage(): Partial<PersistedState> {
  if (typeof window === "undefined") return {};
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return {};
    return JSON.parse(raw) as Partial<PersistedState>;
  } catch {
    return {};
  }
}

async function loadDemoCsvRows(): Promise<Complaint[]> {
  const res = await fetch(DEMO_CSV_URL, { cache: "no-store" });
  if (!res.ok) {
    throw new Error(`Could not load demonstration dataset (${DEMO_CSV_URL})`);
  }
  const csvText = await res.text();
  const wb = XLSX.read(csvText, { type: "string" });
  const sheet = wb.Sheets[wb.SheetNames[0]];
  const rows = XLSX.utils.sheet_to_json<Record<string, unknown>>(sheet, { defval: "" });

  return rows
    .map((r) => {
      const id = String(r.complaint_id ?? "").trim();
      const narrative = String(r.narrative ?? "").trim();
      if (!id || !narrative) return null;
      const amtRaw = String(r.amount_inr ?? "").trim();
      const amt = amtRaw !== "" ? Number(amtRaw) : null;
      return {
        id,
        source: String(r.source ?? "SYNTHETIC DEMONSTRATION DATA").trim(),
        narrative,
        reported_at: String(r.reported_at ?? "").trim() || new Date().toISOString(),
        amount_inr: amt !== null && Number.isFinite(amt) ? amt : null,
      } as Complaint;
    })
    .filter((c): c is Complaint => c !== null);
}

export function TraceGridProvider({ children }: { children: React.ReactNode }) {
  const [hydrated, setHydrated] = useState(false);
  const [initialLoading, setInitialLoading] = useState(true);
  const [complaints, setComplaints] = useState<ProcessedComplaint[]>([]);
  const [notices, setNotices] = useState<GeneratedNoticeRecord[]>([]);
  const [monitorAlerts, setMonitorAlerts] = useState<MonitorAlert[]>([]);
  const [lastRescanResults, setLastRescanResults] = useState<MonitorRescanResult[]>([]);
  const [lastRescanAt, setLastRescanAt] = useState<string | null>(null);
  const [scoringConfig, setScoringConfig] = useState<ScoringConfig | null>(null);
  const [apiOnline, setApiOnline] = useState<boolean | null>(null);
  const [connectionState, setConnectionState] = useState<ConnectionState>("connecting");
  const [diagnostics, setDiagnostics] = useState<EndpointDiagnostics>(INITIAL_DIAGNOSTICS);
  const [demoModeActive, setDemoModeActive] = useState(false);
  const [loadingDemo, setLoadingDemo] = useState(false);
  const [lang, setLang] = useState<Lang>("en");
  const [globalSearch, setGlobalSearch] = useState("");

  useEffect(() => {
    const saved = safeReadStorage();
    if (Array.isArray(saved.complaints)) setComplaints(saved.complaints);
    if (Array.isArray(saved.notices)) setNotices(saved.notices);
    if (Array.isArray(saved.lastRescanResults)) setLastRescanResults(saved.lastRescanResults);
    if (saved.lastRescanAt) setLastRescanAt(saved.lastRescanAt);
    if (typeof saved.demoModeActive === "boolean") setDemoModeActive(saved.demoModeActive);
    if (saved.lang === "en" || saved.lang === "ta") setLang(saved.lang);
    setHydrated(true);
  }, []);

  useEffect(() => {
    if (!hydrated) return;
    try {
      const payload: PersistedState = {
        complaints,
        notices,
        lastRescanResults,
        lastRescanAt,
        demoModeActive,
        lang,
      };
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(payload));
    } catch {
      // ignore quota errors
    }
  }, [hydrated, complaints, notices, lastRescanResults, lastRescanAt, demoModeActive, lang]);

  const refreshBackendMeta = useCallback(async () => {
    setConnectionState("connecting");
    setDiagnostics((prev) => ({
      ...prev,
      health: "loading",
      scoring: "loading",
      clusters: "loading",
      alerts: "loading",
      errorMessage: null,
    }));

    const now = new Date().toISOString();
    let healthOk = false;
    try {
      await checkHealth();
      healthOk = true;
      setApiOnline(true);
    } catch (err) {
      setApiOnline(false);
      setConnectionState("failed");
      setDiagnostics({
        health: "fail",
        scoring: "fail",
        clusters: "fail",
        alerts: "fail",
        alertsCount: 0,
        clustersCount: 0,
        lastCheckedAt: now,
        errorMessage:
          err instanceof Error
            ? err.message
            : "Could not reach backend API. Verify the FastAPI server is running.",
      });
      setInitialLoading(false);
      return;
    }

    const [cfgRes, alertRes, clusterRes] = await Promise.allSettled([
      fetchScoringConfig(),
      fetchMonitorAlerts(50),
      fetchClusters(),
    ]);

    const scoringStatus = cfgRes.status === "fulfilled" ? "ok" : "fail";
    if (cfgRes.status === "fulfilled") setScoringConfig(cfgRes.value);

    let alertsStatus: EndpointDiagnostics["alerts"] = "fail";
    let alertsCount = 0;
    if (alertRes.status === "fulfilled") {
      const list = alertRes.value?.alerts ?? [];
      setMonitorAlerts(list);
      alertsCount = list.length;
      alertsStatus = list.length > 0 ? "ok" : "empty";
    }

    let clustersStatus: EndpointDiagnostics["clusters"] = "fail";
    let clustersCount = 0;
    if (clusterRes.status === "fulfilled") {
      const nodes = clusterRes.value?.nodes ?? [];
      clustersCount = nodes.length;
      clustersStatus = nodes.length > 0 ? "ok" : "empty";
    }

    const anyDataEndpointFailed =
      scoringStatus === "fail" || alertsStatus === "fail" || clustersStatus === "fail";

    setDiagnostics({
      health: healthOk ? "ok" : "fail",
      scoring: scoringStatus,
      clusters: clustersStatus,
      alerts: alertsStatus,
      alertsCount,
      clustersCount,
      lastCheckedAt: now,
      errorMessage: anyDataEndpointFailed
        ? "Health check succeeded, but one or more backend data endpoints failed to respond."
        : null,
    });

    if (anyDataEndpointFailed) {
      setConnectionState("data_unavailable");
    } else {
      setConnectionState("connected");
    }

    setInitialLoading(false);
  }, []);

  useEffect(() => {
    refreshBackendMeta();
  }, [refreshBackendMeta]);

  const addProcessedComplaint = useCallback((item: ProcessedComplaint) => {
    setComplaints((prev) => {
      const idx = prev.findIndex((p) => p.complaint.id === item.complaint.id);
      if (idx >= 0) {
        const copy = [...prev];
        copy[idx] = item;
        return copy;
      }
      return [item, ...prev];
    });
  }, []);

  const addNoticeRecord = useCallback((record: GeneratedNoticeRecord) => {
    setNotices((prev) => [record, ...prev]);
  }, []);

  const recordVerification = useCallback(
    async (targetId: string, status: VerificationStatus, notes: string) => {
      const res = await verifyTarget({
        target_id: targetId,
        status,
        analyst_notes: notes,
      });

      setComplaints((prev) =>
        prev.map((item) => {
          const matchesComplaint = item.complaint.id === targetId;
          const matchesIndicator = item.indicators.some(
            (ind) => ind.value.toLowerCase().includes(targetId.toLowerCase())
          );
          if (matchesComplaint || matchesIndicator) {
            return {
              ...item,
              verification_status: res.status,
              analyst_notes: notes,
              verified_at: res.updated_at,
            };
          }
          return item;
        })
      );
    },
    []
  );

  const setRescanResults = useCallback((results: MonitorRescanResult[], timestamp: string) => {
    setLastRescanResults(results);
    setLastRescanAt(timestamp);
  }, []);

  const loadDemoDataset = useCallback(async (): Promise<{ loaded: number; mode: DataOrigin }> => {
    setLoadingDemo(true);
    try {
      const seedRows = await loadDemoCsvRows();
      const alreadyLoaded = new Set(complaints.map((c) => c.complaint.id));
      const pendingRows = seedRows.filter((r) => !alreadyLoaded.has(r.id));

      if (pendingRows.length === 0) {
        setDemoModeActive(true);
        return { loaded: 0, mode: "demo_synthetic" };
      }

      const results: ProcessedComplaint[] = [];
      let anySucceeded = false;

      for (const sample of pendingRows) {
        const res = await ingestComplaint(sample);
        anySucceeded = true;
        results.push({
          complaint: sample,
          indicators: res.indicators || [],
          classification: res.classification,
          risk: res.risk,
          processed_at: new Date().toISOString(),
          origin: "demo_synthetic",
          verification_status: "pending",
        });
      }

      setComplaints((prev) => {
        const newIds = new Set(results.map((r) => r.complaint.id));
        return [...results, ...prev.filter((p) => !newIds.has(p.complaint.id))];
      });
      setDemoModeActive(true);
      setApiOnline(anySucceeded ? true : apiOnline);
      if (anySucceeded) setConnectionState("connected");
      return { loaded: results.length, mode: "demo_synthetic" };
    } catch (err) {
      setConnectionState("failed");
      setDiagnostics((prev) => ({
        ...prev,
        errorMessage:
          err instanceof Error
            ? err.message
            : "Failed to process demonstration dataset via POST /api/upload/.",
      }));
      throw err;
    } finally {
      setLoadingDemo(false);
    }
  }, [complaints, apiOnline]);

  const clearSession = useCallback(() => {
    setComplaints([]);
    setNotices([]);
    setDemoModeActive(false);
    setLastRescanResults([]);
    setLastRescanAt(null);
    if (typeof window !== "undefined") {
      window.localStorage.removeItem(STORAGE_KEY);
    }
  }, []);

  return (
    <TraceGridContext.Provider
      value={{
        complaints,
        notices,
        monitorAlerts,
        lastRescanResults,
        lastRescanAt,
        scoringConfig,
        apiOnline,
        connectionState,
        diagnostics,
        initialLoading,
        demoModeActive,
        loadingDemo,
        lang,
        globalSearch,
        setGlobalSearch,
        setLang,
        addProcessedComplaint,
        addNoticeRecord,
        recordVerification,
        refreshBackendMeta,
        setRescanResults,
        loadDemoDataset,
        clearSession,
      }}
    >
      {children}
    </TraceGridContext.Provider>
  );
}

export function useTraceGrid() {
  const ctx = useContext(TraceGridContext);
  if (!ctx) {
    throw new Error("useTraceGrid must be used within TraceGridProvider");
  }
  return ctx;
}
