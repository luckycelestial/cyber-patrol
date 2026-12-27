"use client";

<<<<<<< HEAD
import { useEffect, useState } from "react";
import {
  fetchScoringConfig,
  fetchSystemStatus,
  triggerRescan,
  type ScoringConfig,
  type SystemStatus,
} from "@/lib/api";

export default function SettingsPage() {
  const [scoring, setScoring] = useState<ScoringConfig | null>(null);
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [rescanning, setRescanning] = useState(false);
  const [rescanMsg, setRescanMsg] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const [sc, st] = await Promise.all([fetchScoringConfig(), fetchSystemStatus()]);
        if (!active) return;
        setScoring(sc);
        setStatus(st);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Failed to load settings.");
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, []);

  async function handleRescan() {
    setRescanning(true);
    setRescanMsg(null);
    setError(null);
    try {
      const res = await triggerRescan();
      setRescanMsg(`Rescan completed for ${res.rescanned} monitored target(s).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Monitor rescan failed.");
    } finally {
      setRescanning(false);
    }
  }

  return (
    <main className="p-8 max-w-4xl mx-auto space-y-6">
      <div>
        <h1 className="text-2xl font-bold mb-1">Scoring & System Settings</h1>
        <p className="text-slate-400 text-sm">
          Read-only view of configured scoring weights, active runtime capabilities, and manual
          monitoring re-scan trigger.
        </p>
      </div>

      {error && (
        <div className="rounded-lg border border-red-800 bg-red-950/50 p-4 text-sm text-red-300">
          {error}
        </div>
      )}

      <section className="rounded-lg border border-slate-800 bg-slate-900 p-5 space-y-3">
        <h2 className="text-lg font-semibold">Runtime Capabilities</h2>
        {loading || !status ? (
          <p className="text-sm text-slate-400">Loading status...</p>
        ) : (
          <dl className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
            {Object.entries(status).map(([key, value]) => (
              <div key={key} className="rounded border border-slate-800 bg-slate-950 p-3">
                <dt className="text-xs text-slate-400 font-mono">{key}</dt>
                <dd className="font-medium mt-1">{String(value)}</dd>
              </div>
            ))}
          </dl>
        )}
      </section>

      <section className="rounded-lg border border-slate-800 bg-slate-900 p-5 space-y-3">
        <h2 className="text-lg font-semibold">Scoring Configuration</h2>
        {loading || !scoring ? (
          <p className="text-sm text-slate-400">Loading scoring weights...</p>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm">
            <div className="rounded border border-slate-800 bg-slate-950 p-4">
              <h3 className="text-xs uppercase text-slate-400 mb-2">Red-Flag Weights</h3>
              <ul className="space-y-1">
                {Object.entries(scoring.weights).map(([flag, weight]) => (
                  <li key={flag} className="flex justify-between">
                    <span className="font-mono text-xs">{flag}</span>
                    <span>{weight}</span>
                  </li>
                ))}
              </ul>
            </div>
            <div className="rounded border border-slate-800 bg-slate-950 p-4">
              <h3 className="text-xs uppercase text-slate-400 mb-2">Thresholds</h3>
              <ul className="space-y-1">
                {Object.entries(scoring.thresholds).map(([level, value]) => (
                  <li key={level} className="flex justify-between">
                    <span className="capitalize">{level}</span>
                    <span>{value}%</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        )}
      </section>

      <section className="rounded-lg border border-slate-800 bg-slate-900 p-5 space-y-3">
        <h2 className="text-lg font-semibold">Periodic Monitor</h2>
        <p className="text-xs text-slate-400">
          Manually trigger a re-scan of targets already registered in <code>monitored_targets</code>.
          Live scans enforce public HTTP(S) validation and timeouts.
        </p>
        <button
          type="button"
          disabled={rescanning}
          onClick={handleRescan}
          className="rounded bg-blue-600 hover:bg-blue-500 disabled:opacity-50 px-4 py-2 text-sm font-medium text-white"
        >
          {rescanning ? "Rescanning..." : "Trigger Re-scan Now"}
        </button>
        {rescanMsg && <p className="text-xs text-emerald-300">{rescanMsg}</p>}
      </section>
    </main>
=======
import React, { useState } from "react";
import { RefreshCw, Trash2, AlertCircle, CheckCircle2, AlertTriangle } from "lucide-react";
import { API_BASE } from "@/lib/api";
import { useTraceGrid } from "@/lib/store";
import { getTranslation } from "@/lib/i18n";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";

export default function SettingsPage() {
  const {
    lang,
    scoringConfig,
    connectionState,
    diagnostics,
    refreshBackendMeta,
    clearSession,
    complaints,
    notices,
  } = useTraceGrid();
  const t = getTranslation(lang);
  const [refreshing, setRefreshing] = useState(false);

  const handleRefresh = async () => {
    setRefreshing(true);
    try {
      await refreshBackendMeta();
    } finally {
      setRefreshing(false);
    }
  };

  const endpointRows = [
    {
      name: "Health Check",
      path: "GET /health",
      status: diagnostics.health,
      note: diagnostics.health === "ok" ? "Server responding" : "Unreachable",
    },
    {
      name: "Scoring Configuration",
      path: "GET /api/config/scoring",
      status: diagnostics.scoring,
      note:
        diagnostics.scoring === "ok"
          ? "Weights & thresholds loaded"
          : "Failed to load configuration",
    },
    {
      name: "Monitor Alerts",
      path: "GET /api/monitor/alerts",
      status: diagnostics.alerts,
      note:
        diagnostics.alerts === "ok"
          ? `${diagnostics.alertsCount} live alert(s) returned`
          : diagnostics.alerts === "empty"
          ? "Connected — 0 alerts recorded"
          : "Endpoint request failed",
    },
    {
      name: "Infrastructure Clusters",
      path: "GET /api/clusters/",
      status: diagnostics.clusters,
      note:
        diagnostics.clusters === "ok"
          ? `${diagnostics.clustersCount} node(s) returned`
          : diagnostics.clusters === "empty"
          ? "Connected — backend currently returns empty graph"
          : "Endpoint request failed",
    },
    {
      name: "Complaint Listing",
      path: "GET /api/complaints (not exposed)",
      status: "unavailable" as const,
      note: "Not available in current backend; metrics use session uploads via POST /api/upload/",
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title={t.pages.settings.title}
        subtitle={t.pages.settings.subtitle}
        actions={
          <button
            type="button"
            onClick={handleRefresh}
            disabled={refreshing}
            className="tg-btn-secondary"
          >
            <RefreshCw
              className={`h-4 w-4 ${refreshing ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            Run Diagnostics
          </button>
        }
      />

      {diagnostics.errorMessage && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-[14px] border border-status-warning-border bg-status-warning-bg px-5 py-3.5 text-sm text-status-warning"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{diagnostics.errorMessage}</span>
        </div>
      )}

      {/* Endpoint Diagnostics Card */}
      <section className="tg-card overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline px-6 py-4">
          <div>
            <h2 className="text-base font-semibold text-ink">Backend Endpoint Diagnostics</h2>
            <p className="mt-0.5 text-xs text-ink-secondary">
              API Base: <code className="font-mono text-ink">{API_BASE}</code>
              {diagnostics.lastCheckedAt
                ? ` • Last checked ${new Date(diagnostics.lastCheckedAt).toLocaleTimeString("en-IN")}`
                : ""}
            </p>
          </div>
          <StatusBadge
            label={
              connectionState === "connected"
                ? "Connected"
                : connectionState === "data_unavailable"
                ? "Data unavailable"
                : connectionState === "failed"
                ? "Connection failed"
                : "Connecting..."
            }
            tone={
              connectionState === "connected"
                ? "success"
                : connectionState === "data_unavailable"
                ? "warning"
                : connectionState === "failed"
                ? "critical"
                : "neutral"
            }
            icon={
              connectionState === "connected"
                ? "check"
                : connectionState === "data_unavailable"
                ? "warn"
                : connectionState === "failed"
                ? "alert"
                : "clock"
            }
          />
        </div>
        <div className="overflow-x-auto">
          <table className="w-full divide-y divide-hairline">
            <thead className="bg-slate-50/80">
              <tr>
                <th className="tg-th">Capability</th>
                <th className="tg-th">Endpoint</th>
                <th className="tg-th">Status</th>
                <th className="tg-th">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-hairline bg-surface">
              {endpointRows.map((row) => (
                <tr key={row.name} className="hover:bg-slate-50/70">
                  <td className="tg-td font-medium text-ink">{row.name}</td>
                  <td className="tg-td font-mono text-xs text-ink-secondary">{row.path}</td>
                  <td className="tg-td">
                    {row.status === "ok" ? (
                      <span className="inline-flex items-center gap-1.5 text-xs font-medium text-status-success">
                        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                        OK
                      </span>
                    ) : row.status === "empty" ? (
                      <StatusBadge label="Empty" tone="info" icon="info" />
                    ) : row.status === "unavailable" ? (
                      <StatusBadge label="Not Exposed" tone="neutral" icon="help" />
                    ) : row.status === "loading" ? (
                      <StatusBadge label="Checking" tone="neutral" icon="clock" />
                    ) : (
                      <span className="inline-flex items-center gap-1.5 text-xs font-medium text-status-critical">
                        <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
                        Failed
                      </span>
                    )}
                  </td>
                  <td className="tg-td text-xs text-ink-secondary">{row.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Session Cache */}
        <section className="tg-card p-6">
          <h2 className="text-base font-semibold text-ink">Browser Session Storage</h2>
          <p className="mt-1 text-xs text-ink-secondary">
            Processed complaints uploaded via <code className="font-mono">POST /api/upload/</code>{" "}
            and draft notice history are persisted in local browser storage during your session.
          </p>
          <div className="mt-4 flex items-center justify-between rounded-xl border border-hairline bg-canvas p-4">
            <div className="text-sm text-ink">
              <span className="font-semibold">{complaints.length}</span> complaint(s) &bull;{" "}
              <span className="font-semibold">{notices.length}</span> draft notice(s)
            </div>
            <button
              type="button"
              onClick={clearSession}
              className="inline-flex items-center gap-1.5 rounded-xl border border-status-critical-border bg-status-critical-bg px-3 py-1.5 text-xs font-medium text-status-critical hover:bg-red-100"
            >
              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
              Clear Session
            </button>
          </div>
        </section>

        {/* Scoring Config */}
        <section className="tg-card p-6">
          <h2 className="text-base font-semibold text-ink">Risk Scoring Weights (Read-Only)</h2>
          <p className="mt-1 text-xs text-ink-secondary">
            Loaded from <code className="font-mono">GET /api/config/scoring</code>.
          </p>

          {!scoringConfig ? (
            <div className="mt-4 rounded-xl border border-hairline bg-canvas p-4 text-xs text-ink-secondary">
              Scoring configuration unavailable. Verify the backend is connected and run diagnostics.
            </div>
          ) : (
            <div className="mt-4 space-y-4">
              <ul className="divide-y divide-hairline rounded-xl border border-hairline">
                {Object.entries(scoringConfig.weights).map(([key, val]) => (
                  <li key={key} className="flex items-center justify-between px-4 py-2.5 text-xs">
                    <span className="font-mono text-ink">{key}</span>
                    <span className="rounded-md bg-brand-subtle px-2 py-0.5 font-semibold text-brand">
                      +{val}
                    </span>
                  </li>
                ))}
              </ul>
              <div className="grid grid-cols-3 gap-3 text-center text-xs">
                <div className="rounded-xl border border-status-success-border bg-status-success-bg p-3">
                  <div className="text-status-success">Low</div>
                  <div className="mt-0.5 text-base font-bold text-ink">
                    {scoringConfig.thresholds.low}%
                  </div>
                </div>
                <div className="rounded-xl border border-status-warning-border bg-status-warning-bg p-3">
                  <div className="text-status-warning">Medium</div>
                  <div className="mt-0.5 text-base font-bold text-ink">
                    {scoringConfig.thresholds.medium}%
                  </div>
                </div>
                <div className="rounded-xl border border-status-critical-border bg-status-critical-bg p-3">
                  <div className="text-status-critical">High</div>
                  <div className="mt-0.5 text-base font-bold text-ink">
                    {scoringConfig.thresholds.high}%
                  </div>
                </div>
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
>>>>>>> origin/ui-updates
  );
}
