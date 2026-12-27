"use client";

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
  );
}
