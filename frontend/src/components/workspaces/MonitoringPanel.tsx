"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Activity, AlertCircle, CheckCircle2, Loader2, RefreshCw } from "lucide-react";
import { fetchMonitorAlerts, triggerMonitorRescan } from "@/lib/api";
import { useTraceGrid } from "@/lib/store";
import { getTranslation } from "@/lib/i18n";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";

export function MonitoringPanel() {
  const {
    lang,
    monitorAlerts,
    lastRescanResults,
    lastRescanAt,
    setRescanResults,
    refreshBackendMeta,
  } = useTraceGrid();
  const t = getTranslation(lang);

  const [scanning, setScanning] = useState(false);
  const [refreshingAlerts, setRefreshingAlerts] = useState(false);
  const [localAlerts, setLocalAlerts] = useState(monitorAlerts);
  const [statusMsg, setStatusMsg] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  useEffect(() => {
    setLocalAlerts(monitorAlerts);
  }, [monitorAlerts]);

  const handleRefreshAlerts = async () => {
    setRefreshingAlerts(true);
    setStatusMsg(null);
    try {
      const resp = await fetchMonitorAlerts(50);
      setLocalAlerts(resp.alerts);
      await refreshBackendMeta();
    } catch (err) {
      setStatusMsg({
        type: "err",
        text: err instanceof Error ? err.message : "Failed to load alerts from GET /api/monitor/alerts.",
      });
    } finally {
      setRefreshingAlerts(false);
    }
  };

  const handleRescanNow = async () => {
    setScanning(true);
    setStatusMsg(null);
    try {
      const resp = await triggerMonitorRescan();
      setRescanResults(resp.results, new Date().toISOString());
      const alertsResp = await fetchMonitorAlerts(50);
      setLocalAlerts(alertsResp.alerts);
      await refreshBackendMeta();
      setStatusMsg({
        type: "ok",
        text: `Live re-scan completed for ${resp.rescanned} monitored domain(s) via POST /api/monitor/rescan.`,
      });
    } catch (err) {
      setStatusMsg({
        type: "err",
        text: err instanceof Error ? err.message : "Re-scan request failed.",
      });
    } finally {
      setScanning(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-ink-secondary">
          Live domain change monitoring via APScheduler and SQLite alerts.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleRefreshAlerts}
            disabled={refreshingAlerts}
            className="tg-btn-secondary text-xs"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${refreshingAlerts ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            Refresh Alerts
          </button>
          <button
            type="button"
            onClick={handleRescanNow}
            disabled={scanning}
            className="tg-btn-primary text-xs"
          >
            {scanning ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Activity className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            {scanning ? "Re-scanning..." : "Run Re-scan Now"}
          </button>
        </div>
      </div>

      {statusMsg && (
        <div
          role="status"
          className={`mb-5 flex items-start gap-2 rounded-xl border px-4 py-2.5 text-xs ${
            statusMsg.type === "ok"
              ? "border-status-success-border bg-status-success-bg text-status-success"
              : "border-status-critical-border bg-status-critical-bg text-status-critical"
          }`}
        >
          {statusMsg.type === "ok" ? (
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          ) : (
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          )}
          <span>{statusMsg.text}</span>
        </div>
      )}

      {/* Monitored Targets Latest Re-scan Table */}
      <section className="tg-card overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline px-5 py-4">
          <div>
            <h2 className="text-sm font-semibold text-navy">
              Monitored Domains ({lastRescanResults.length})
            </h2>
            <p className="text-xs text-ink-secondary">
              {lastRescanAt
                ? `Last manual re-scan: ${new Date(lastRescanAt).toLocaleString("en-IN")}`
                : "Click 'Run Re-scan Now' to query all tracked domains in monitored_targets."}
            </p>
          </div>
        </div>

        {lastRescanResults.length === 0 ? (
          <div className="px-6 py-10 text-center text-sm text-ink-secondary">
            No manual re-scan run in this session yet. Click{" "}
            <strong className="text-navy">Run Re-scan Now</strong> to execute{" "}
            <code className="font-mono">POST /api/monitor/rescan</code>.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full divide-y divide-hairline">
              <thead className="bg-slate-50">
                <tr>
                  <th className="tg-th">Domain</th>
                  <th className="tg-th">Resolved IP</th>
                  <th className="tg-th">HTTP Status</th>
                  <th className="tg-th">Blacklist</th>
                  <th className="tg-th">Alerts Emitted</th>
                  <th className="tg-th">Last Checked</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline bg-surface">
                {lastRescanResults.map((row) => (
                  <tr key={row.target_id} className="hover:bg-slate-50">
                    <td className="tg-td font-mono text-xs font-medium">
                      <Link
                        href={`/investigate?url=${encodeURIComponent(row.url)}`}
                        className="text-brand hover:underline"
                      >
                        {row.target_id}
                      </Link>
                    </td>
                    <td className="tg-td font-mono text-xs text-ink">{row.ip || "—"}</td>
                    <td className="tg-td text-xs text-ink">
                      {row.status_code != null ? (
                        <StatusBadge
                          label={String(row.status_code)}
                          tone={row.status_code >= 400 ? "warning" : "success"}
                        />
                      ) : (
                        <StatusBadge label="No response" tone="neutral" />
                      )}
                    </td>
                    <td className="tg-td">
                      <StatusBadge
                        label={row.blacklisted ? "Blacklist Match" : "Not Listed"}
                        tone={row.blacklisted ? "critical" : "success"}
                        icon={row.blacklisted ? "alert" : "check"}
                      />
                    </td>
                    <td className="tg-td text-xs">
                      {row.alerts_emitted.length > 0 ? (
                        <div className="flex flex-wrap gap-1">
                          {row.alerts_emitted.map((a, i) => (
                            <StatusBadge key={i} label={a.alert_type} tone="warning" icon="warn" />
                          ))}
                        </div>
                      ) : (
                        <span className="text-ink-muted">No changes</span>
                      )}
                    </td>
                    <td className="tg-td whitespace-nowrap text-xs text-ink-secondary">
                      {new Date(row.checked_at).toLocaleString("en-IN")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Change Alerts History */}
      <section className="tg-card mt-6 overflow-hidden">
        <div className="border-b border-hairline px-5 py-4">
          <h2 className="text-sm font-semibold text-navy">
            Change Alert Log ({localAlerts.length})
          </h2>
          <p className="text-xs text-ink-secondary">
            Emitted by APScheduler / manual re-scans from{" "}
            <code className="font-mono">GET /api/monitor/alerts</code>.
          </p>
        </div>

        {localAlerts.length === 0 ? (
          <div className="px-6 py-10 text-center text-sm text-ink-secondary">
            No change alerts recorded in SQLite <code className="font-mono">monitor_alerts</code>{" "}
            yet.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full divide-y divide-hairline">
              <thead className="bg-slate-50">
                <tr>
                  <th className="tg-th">ID</th>
                  <th className="tg-th">Domain</th>
                  <th className="tg-th">Alert Type</th>
                  <th className="tg-th">Details</th>
                  <th className="tg-th">Detected At</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline bg-surface">
                {localAlerts.map((alert) => (
                  <tr key={alert.id} className="hover:bg-slate-50">
                    <td className="tg-td font-mono text-xs text-ink-secondary">#{alert.id}</td>
                    <td className="tg-td font-mono text-xs font-medium text-navy">
                      {alert.target_id}
                    </td>
                    <td className="tg-td">
                      <StatusBadge
                        label={alert.alert_type}
                        tone={alert.alert_type.includes("BLACKLIST") ? "critical" : "warning"}
                        icon={alert.alert_type.includes("BLACKLIST") ? "alert" : "warn"}
                      />
                    </td>
                    <td className="tg-td text-xs text-ink">{alert.details}</td>
                    <td className="tg-td whitespace-nowrap text-xs text-ink-secondary">
                      {new Date(alert.detected_at).toLocaleString("en-IN")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
