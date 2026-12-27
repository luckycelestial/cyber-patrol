"use client";

<<<<<<< HEAD
import { useEffect, useState } from "react";
import Link from "next/link";
import {
  fetchAlerts,
  fetchClusters,
  fetchInvestigations,
  type ClustersResponse,
  type InvestigationSummary,
  type MonitorAlert,
} from "@/lib/api";
import { VerifyBadge } from "@/components/VerifyBadge";

export default function DashboardPage() {
  const [investigations, setInvestigations] = useState<InvestigationSummary[]>([]);
  const [clusters, setClusters] = useState<ClustersResponse | null>(null);
  const [alerts, setAlerts] = useState<MonitorAlert[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const [invRes, clRes, alRes] = await Promise.all([
          fetchInvestigations(25),
          fetchClusters(),
          fetchAlerts(10),
        ]);
        if (!active) return;
        setInvestigations(invRes.investigations);
        setClusters(clRes);
        setAlerts(alRes.alerts);
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Unable to load dashboard data from backend API.");
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, []);

  const pendingCount = investigations.filter((i) => i.status === "pending").length;
  const verifiedFraudCount = investigations.filter((i) => i.status === "verified_fraud").length;

  return (
    <main className="p-8 max-w-6xl mx-auto space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold mb-1">Cyber-Patrol Dashboard</h1>
          <p className="text-slate-400 text-sm">
            Active triage overview, evidence-linked clusters, and recent monitoring alerts.
          </p>
        </div>
        <div className="flex gap-3">
          <Link
            href="/upload"
            className="rounded bg-blue-600 hover:bg-blue-500 px-4 py-2 text-sm font-medium text-white"
          >
            Submit Complaint
          </Link>
          <Link
            href="/verify"
            className="rounded border border-slate-700 bg-slate-900 hover:bg-slate-800 px-4 py-2 text-sm font-medium text-slate-200"
          >
            Verification Queue
          </Link>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-red-800 bg-red-950/50 p-4 text-sm text-red-300">
          Backend connection error: {error}
        </div>
      )}

      <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
          <div className="text-xs text-slate-400">Complaints Loaded</div>
          <div className="text-3xl font-bold mt-1">{loading ? "—" : investigations.length}</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
          <div className="text-xs text-slate-400">Pending Review</div>
          <div className="text-3xl font-bold mt-1">{loading ? "—" : pendingCount}</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
          <div className="text-xs text-slate-400">Verified Fraud</div>
          <div className="text-3xl font-bold mt-1">{loading ? "—" : verifiedFraudCount}</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
          <div className="text-xs text-slate-400">Evidence Clusters</div>
          <div className="text-3xl font-bold mt-1">{loading ? "—" : clusters?.summary.total_clusters ?? 0}</div>
        </div>
      </section>

      <section className="rounded-lg border border-slate-800 bg-slate-900 p-5">
        <h2 className="text-lg font-semibold mb-3">Recent Investigations</h2>
        {loading ? (
          <p className="text-sm text-slate-400">Loading investigations...</p>
        ) : investigations.length === 0 ? (
          <p className="text-sm text-slate-400">
            No complaints persisted yet. Use{" "}
            <Link href="/upload" className="text-blue-400 underline">
              Upload
            </Link>{" "}
            to run the first triage workflow.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-800 text-xs uppercase text-slate-400">
                <tr>
                  <th className="py-2 pr-4">Complaint ID</th>
                  <th className="py-2 pr-4">Fraud Type</th>
                  <th className="py-2 pr-4">Indicators</th>
                  <th className="py-2 pr-4">Risk</th>
                  <th className="py-2 pr-4">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80">
                {investigations.slice(0, 10).map((item) => (
                  <tr key={item.complaint_id}>
                    <td className="py-2.5 pr-4 font-mono text-xs">{item.complaint_id}</td>
                    <td className="py-2.5 pr-4">{item.fraud_type}</td>
                    <td className="py-2.5 pr-4">{item.indicator_count}</td>
                    <td className="py-2.5 pr-4">{item.overall_risk.toFixed(1)}%</td>
                    <td className="py-2.5 pr-4">
                      <VerifyBadge status={item.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="rounded-lg border border-slate-800 bg-slate-900 p-5">
        <h2 className="text-lg font-semibold mb-3">Recent Monitor Alerts</h2>
        {loading ? (
          <p className="text-sm text-slate-400">Loading alerts...</p>
        ) : alerts.length === 0 ? (
          <p className="text-sm text-slate-400">No monitoring alerts recorded.</p>
        ) : (
          <ul className="space-y-2 text-sm">
            {alerts.map((alert) => (
              <li
                key={alert.id}
                className="rounded border border-slate-800 bg-slate-950 px-3 py-2 flex flex-wrap justify-between gap-2"
              >
                <span>
                  <span className="font-mono text-xs text-amber-300 mr-2">{alert.alert_type}</span>
                  <span className="font-medium">{alert.target_id}</span>: {alert.details}
                </span>
                <span className="text-xs text-slate-500">{alert.detected_at}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </main>
=======
import React, { useMemo } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  ChevronRight,
  FileSpreadsheet,
  Globe,
  Loader2,
  ScanSearch,
  ShieldCheck,
  Upload,
} from "lucide-react";
import { useTraceGrid } from "@/lib/store";
import { parseExtendedIndicators } from "@/lib/demoData";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { VerifyBadge } from "@/components/VerifyBadge";

const WORKFLOW_STAGES = [
  { label: "Upload", href: "/upload" },
  { label: "Extract", href: "/investigate?tab=indicators" },
  { label: "Investigate", href: "/investigate" },
  { label: "Correlate", href: "/clusters" },
  { label: "Review", href: "/verify" },
  { label: "Report", href: "/reports" },
];

type Severity = "Critical" | "High" | "Medium" | "Low";

function severityTone(sev: Severity): "critical" | "warning" | "info" | "success" {
  switch (sev) {
    case "Critical":
      return "critical";
    case "High":
      return "warning";
    case "Medium":
      return "info";
    default:
      return "success";
  }
}

export default function OverviewPage() {
  const {
    complaints,
    monitorAlerts,
    connectionState,
    initialLoading,
    demoModeActive,
    loadingDemo,
    loadDemoDataset,
  } = useTraceGrid();

  const metrics = useMemo(() => {
    const uniqueDomains = new Set<string>();
    const indicatorCounts = new Map<string, string[]>();
    let totalIndicators = 0;
    let pendingVerify = 0;

    for (const item of complaints) {
      totalIndicators += item.indicators.length;
      if (item.verification_status === "pending" || item.verification_status === "needs_review") {
        pendingVerify += 1;
      }

      for (const ind of item.indicators) {
        const key = `${ind.type}:${ind.value.toLowerCase()}`;
        const list = indicatorCounts.get(key) || [];
        if (!list.includes(item.complaint.id)) list.push(item.complaint.id);
        indicatorCounts.set(key, list);

        if (ind.type === "url") {
          try {
            uniqueDomains.add(new URL(ind.value).hostname.toLowerCase());
          } catch {
            // ignore
          }
        } else if (ind.type === "domain") {
          uniqueDomains.add(ind.value.toLowerCase());
        }
      }

      parseExtendedIndicators(item.complaint.narrative).domains.forEach((d) =>
        uniqueDomains.add(d)
      );
    }

    const sharedLinks = Array.from(indicatorCounts.values()).filter(
      (cids) => cids.length > 1
    ).length;

    return {
      totalComplaints: complaints.length,
      uniqueDomains: uniqueDomains.size,
      totalIndicators,
      sharedLinks,
      pendingVerify,
    };
  }, [complaints]);

  const recentActivity = useMemo(() => {
    return complaints.slice(0, 7).map((item) => {
      const urlInd = item.indicators.find((i) => i.type === "url" || i.type === "domain");
      let domain = "—";
      if (urlInd) {
        try {
          domain = new URL(urlInd.value).hostname;
        } catch {
          domain = urlInd.value;
        }
      }
      const risk = item.risk.overall_risk;
      const riskLevel: Severity =
        risk >= 80 ? "Critical" : risk >= 60 ? "High" : risk >= 30 ? "Medium" : "Low";
      return {
        id: item.complaint.id,
        domain,
        status: item.verification_status,
        riskLevel,
        updatedAt: item.verified_at || item.processed_at,
      };
    });
  }, [complaints]);

  const attentionItems = useMemo(() => {
    const items: { title: string; detail: string; href: string; severity: Severity }[] = [];

    for (const alert of monitorAlerts) {
      const sev: Severity = alert.alert_type.includes("BLACKLIST")
        ? "Critical"
        : alert.alert_type.includes("UPI")
        ? "High"
        : "Medium";
      items.push({
        title: alert.target_id,
        detail: `${alert.alert_type.replaceAll("_", " ")} — ${alert.details}`,
        href: "/investigate?tab=monitoring",
        severity: sev,
      });
    }

    for (const c of complaints) {
      if (c.verification_status === "pending") {
        items.push({
          title: c.complaint.id,
          detail: `Pending Review • ${c.classification.fraud_type.replaceAll("_", " ")}`,
          href: "/verify",
          severity: c.risk.overall_risk >= 60 ? "High" : "Low",
        });
      }
    }

    const order: Record<Severity, number> = { Critical: 0, High: 1, Medium: 2, Low: 3 };
    return items.sort((a, b) => order[a.severity] - order[b.severity]).slice(0, 4);
  }, [complaints, monitorAlerts]);

  const stageActiveIndex =
    complaints.length === 0
      ? 0
      : metrics.pendingVerify === 0
      ? 5
      : metrics.sharedLinks > 0
      ? 3
      : 1;

  return (
    <div className="space-y-6">
      {/* Header */}
      <PageHeader
        title="Cyber Intelligence Overview"
        subtitle="Monitor complaints, investigate suspicious indicators and review emerging connections."
        badge={
          demoModeActive ? (
            <span className="inline-flex items-center rounded-md border border-hairline bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-ink-secondary">
              Demo Dataset
            </span>
          ) : undefined
        }
        actions={
          <Link href="/upload" className="tg-btn-primary">
            <Upload className="h-4 w-4" aria-hidden="true" />
            Upload Complaint
          </Link>
        }
      />

      {/* Compact Horizontal Workflow Indicator */}
      <nav
        aria-label="Investigation workflow progress"
        className="flex flex-wrap items-center gap-x-2 gap-y-2 border-b border-hairline pb-4 text-xs"
      >
        {WORKFLOW_STAGES.map((stage, idx) => {
          const completed = idx < stageActiveIndex;
          const current = idx === stageActiveIndex;
          return (
            <React.Fragment key={stage.label}>
              <Link
                href={stage.href}
                className={`inline-flex items-center gap-1.5 rounded-md px-2 py-1 font-medium transition-colors ${
                  current
                    ? "bg-brand-subtle text-brand"
                    : completed
                    ? "text-ink hover:bg-slate-200/60"
                    : "text-ink-secondary hover:bg-slate-200/60 hover:text-ink"
                }`}
              >
                <span
                  className={`inline-block h-1.5 w-1.5 rounded-full ${
                    current
                      ? "bg-brand"
                      : completed
                      ? "bg-status-success"
                      : "bg-slate-300"
                  }`}
                  aria-hidden="true"
                />
                {stage.label}
              </Link>
              {idx < WORKFLOW_STAGES.length - 1 && (
                <ChevronRight className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
              )}
            </React.Fragment>
          );
        })}
      </nav>

      {/* Error banner only if backend unreachable */}
      {connectionState === "failed" && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-[14px] border border-status-critical-border bg-status-critical-bg px-5 py-3.5 text-sm text-status-critical"
        >
          <div className="flex items-center gap-2.5">
            <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>Unable to connect to the backend API. Check server status in Settings.</span>
          </div>
          <Link href="/settings" className="tg-btn-secondary text-xs">
            View Diagnostics
          </Link>
        </div>
      )}

      {/* 4 Primary KPI Cards */}
      <section aria-label="Key metrics" className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Complaints Processed"
          value={metrics.totalComplaints}
          icon={FileSpreadsheet}
          loading={initialLoading}
          href="/upload"
        />
        <KpiCard
          label="Domains Identified"
          value={metrics.uniqueDomains}
          icon={Globe}
          loading={initialLoading}
          href="/investigate"
        />
        <KpiCard
          label="Indicators Extracted"
          value={metrics.totalIndicators}
          icon={ScanSearch}
          loading={initialLoading}
          href="/investigate?tab=indicators"
        />
        <KpiCard
          label="Pending Verification"
          value={metrics.pendingVerify}
          icon={ShieldCheck}
          loading={initialLoading}
          href="/verify"
        />
      </section>

      {/* Primary Workspace Split */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Recent Investigation Activity */}
        <section className="tg-card overflow-hidden lg:col-span-2">
          <div className="flex items-center justify-between border-b border-hairline px-6 py-4">
            <h2 className="text-base font-medium text-ink">Recent Investigation Activity</h2>
            <Link
              href="/upload"
              className="inline-flex items-center gap-1 text-xs font-medium text-brand hover:underline"
            >
              View All <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </div>

          {recentActivity.length === 0 ? (
            <div className="px-6 py-12 text-center">
              <p className="text-sm font-medium text-ink">No complaints processed in this session</p>
              <p className="mx-auto mt-1.5 max-w-md text-xs leading-relaxed text-ink-secondary">
                Upload a CSV or Excel complaint file to extract indicators and populate this view.
                You can also load the 18-complaint synthetic demonstration dataset through the live
                upload API.
              </p>
              <div className="mt-5 flex flex-wrap justify-center gap-2.5">
                <Link href="/upload" className="tg-btn-primary text-xs">
                  Upload Complaint
                </Link>
                <button
                  type="button"
                  onClick={() => loadDemoDataset()}
                  disabled={loadingDemo}
                  className="tg-btn-secondary text-xs"
                >
                  {loadingDemo ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                      Loading...
                    </>
                  ) : (
                    "Load Demo Dataset"
                  )}
                </button>
              </div>
              <p className="mt-4 text-xs text-ink-muted">
                Note: The backend does not expose a GET list endpoint for previously stored SQLite
                complaints. Live monitoring alerts are shown on the right.
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full divide-y divide-hairline">
                <thead className="bg-slate-50/70">
                  <tr>
                    <th className="tg-th">Complaint ID</th>
                    <th className="tg-th">Suspicious Domain</th>
                    <th className="tg-th">Status</th>
                    <th className="tg-th">Risk Level</th>
                    <th className="tg-th">Last Updated</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-hairline bg-surface">
                  {recentActivity.map((row) => (
                    <tr key={row.id} className="hover:bg-slate-50/70">
                      <td className="tg-td font-mono text-xs font-medium text-ink">
                        <Link href="/upload" className="hover:text-brand hover:underline">
                          {row.id}
                        </Link>
                      </td>
                      <td className="tg-td font-mono text-xs">
                        {row.domain !== "—" ? (
                          <Link
                            href={`/investigate?url=${encodeURIComponent(`https://${row.domain}`)}`}
                            className="text-brand hover:underline"
                          >
                            {row.domain}
                          </Link>
                        ) : (
                          <span className="text-ink-muted">—</span>
                        )}
                      </td>
                      <td className="tg-td">
                        <VerifyBadge status={row.status} />
                      </td>
                      <td className="tg-td">
                        <StatusBadge label={row.riskLevel} tone={severityTone(row.riskLevel)} />
                      </td>
                      <td className="tg-td whitespace-nowrap text-xs text-ink-secondary">
                        {new Date(row.updatedAt).toLocaleDateString("en-IN", {
                          day: "2-digit",
                          month: "short",
                        })}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Right Column: Attention + Supporting Links */}
        <div className="space-y-6">
          <section className="tg-card overflow-hidden">
            <div className="flex items-center justify-between border-b border-hairline px-5 py-4">
              <h2 className="text-base font-medium text-ink">Investigations Requiring Attention</h2>
              <Link
                href={monitorAlerts.length > 0 ? "/investigate?tab=monitoring" : "/verify"}
                className="text-xs font-medium text-brand hover:underline whitespace-nowrap"
              >
                View All
              </Link>
            </div>

            {initialLoading ? (
              <div className="flex items-center justify-center py-10 text-xs text-ink-secondary">
                <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden="true" />
                Checking alerts...
              </div>
            ) : attentionItems.length === 0 ? (
              <div className="px-5 py-10 text-center text-xs text-ink-secondary">
                No active alerts or pending findings.
              </div>
            ) : (
              <ul className="divide-y divide-hairline">
                {attentionItems.map((item, idx) => (
                  <li key={`${item.title}-${idx}`}>
                    <Link
                      href={item.href}
                      className="block px-5 py-3.5 transition-colors hover:bg-slate-50"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span className="truncate font-mono text-xs font-medium text-ink">
                          {item.title}
                        </span>
                        <StatusBadge label={item.severity} tone={severityTone(item.severity)} />
                      </div>
                      <p className="mt-1 line-clamp-2 text-xs text-ink-secondary">{item.detail}</p>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {/* Supporting Summary (no card overload) */}
          <section className="space-y-3 px-1">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-ink-secondary">
              Intelligence Summary
            </h3>
            <div className="divide-y divide-hairline rounded-[14px] border border-hairline bg-surface shadow-card">
              <Link
                href="/clusters"
                className="flex items-center justify-between px-5 py-3.5 text-sm transition-colors hover:bg-slate-50"
              >
                <span className="text-ink-secondary">Possible Shared Connections</span>
                <span className="inline-flex items-center gap-1.5 font-semibold text-ink">
                  {metrics.sharedLinks}
                  <ArrowRight className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                </span>
              </Link>
              <Link
                href="/investigate?tab=monitoring"
                className="flex items-center justify-between px-5 py-3.5 text-sm transition-colors hover:bg-slate-50"
              >
                <span className="text-ink-secondary">Live Monitoring Alerts</span>
                <span className="inline-flex items-center gap-1.5 font-semibold text-ink">
                  {monitorAlerts.length}
                  <ArrowRight className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                </span>
              </Link>
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}

function KpiCard({
  label,
  value,
  icon: Icon,
  loading,
  href,
}: {
  label: string;
  value: number;
  icon: React.ComponentType<{ className?: string }>;
  loading?: boolean;
  href: string;
}) {
  return (
    <Link
      href={href}
      className="tg-card group flex flex-col justify-between p-5 transition-colors hover:border-brand/40"
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-sm text-ink-secondary">{label}</span>
        <Icon className="h-4 w-4 shrink-0 text-ink-muted group-hover:text-brand" aria-hidden="true" />
      </div>
      <div className="mt-3">
        {loading ? (
          <div className="h-9 w-16 animate-pulse rounded-lg bg-slate-100" />
        ) : (
          <span className="text-3xl font-semibold tracking-tight text-ink">{value}</span>
        )}
      </div>
    </Link>
>>>>>>> origin/ui-updates
  );
}
