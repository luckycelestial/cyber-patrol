"use client";

import { useEffect, useState } from "react";
import { fetchClusters, type ClustersResponse } from "@/lib/api";
import { VerifyBadge } from "@/components/VerifyBadge";

export default function ClustersPage() {
  const [data, setData] = useState<ClustersResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const res = await fetchClusters();
        if (active) setData(res);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Failed to load clusters.");
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, []);

  return (
    <main className="p-8 max-w-6xl mx-auto space-y-6">
      <div>
        <h1 className="text-2xl font-bold mb-1">Evidence Relationship Clusters</h1>
        <p className="text-slate-400 text-sm">
          Links complaints only when they share exact concrete indicators (UPI ID, phone, email, crypto
          address, domain, or URL). Does not link complaints by shared hosting or IP address alone.
        </p>
      </div>

      {error && (
        <div className="rounded-lg border border-red-800 bg-red-950/50 p-4 text-sm text-red-300">
          {error}
        </div>
      )}

      <section className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
          <div className="text-xs text-slate-400">Nodes (Complaints)</div>
          <div className="text-3xl font-bold mt-1">{loading ? "—" : data?.summary.total_nodes ?? 0}</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
          <div className="text-xs text-slate-400">Shared-Indicator Edges</div>
          <div className="text-3xl font-bold mt-1">{loading ? "—" : data?.summary.total_edges ?? 0}</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
          <div className="text-xs text-slate-400">Connected Clusters</div>
          <div className="text-3xl font-bold mt-1">{loading ? "—" : data?.summary.total_clusters ?? 0}</div>
        </div>
      </section>

      <section className="rounded-lg border border-slate-800 bg-slate-900 p-5 space-y-3">
        <h2 className="text-lg font-semibold">Detected Clusters</h2>
        {loading ? (
          <p className="text-sm text-slate-400">Loading clusters...</p>
        ) : !data || data.clusters.length === 0 ? (
          <p className="text-sm text-slate-400">
            No multi-complaint clusters found yet. Submit two or more complaints sharing an exact
            indicator to view relationships.
          </p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {data.clusters.map((cluster) => (
              <div key={cluster.cluster_id} className="rounded border border-slate-800 bg-slate-950 p-4 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-sm font-semibold">{cluster.cluster_id}</span>
                  <span className="text-xs text-slate-400">{cluster.size} complaints</span>
                </div>
                <div className="text-xs text-slate-300">
                  Members: {cluster.member_ids.join(", ")}
                </div>
                <div className="text-xs text-blue-300 break-all">
                  Shared: {cluster.shared_indicators.join(", ")}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="rounded-lg border border-slate-800 bg-slate-900 p-5 space-y-3">
        <h2 className="text-lg font-semibold">Relationship Edges</h2>
        {loading ? (
          <p className="text-sm text-slate-400">Loading edges...</p>
        ) : !data || data.edges.length === 0 ? (
          <p className="text-sm text-slate-400">No relationship edges recorded.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-slate-400 uppercase">
                <tr>
                  <th className="py-2 pr-4">Source</th>
                  <th className="py-2 pr-4">Target</th>
                  <th className="py-2 pr-4">Weight</th>
                  <th className="py-2 pr-4">Evidence</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80">
                {data.edges.map((edge) => (
                  <tr key={`${edge.source}-${edge.target}`}>
                    <td className="py-2 pr-4 font-mono">{edge.source}</td>
                    <td className="py-2 pr-4 font-mono">{edge.target}</td>
                    <td className="py-2 pr-4">{edge.weight}</td>
                    <td className="py-2 pr-4 text-slate-300 break-all">{edge.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {data && data.nodes.length > 0 && (
        <section className="rounded-lg border border-slate-800 bg-slate-900 p-5 space-y-3">
          <h2 className="text-lg font-semibold">All Complaint Nodes</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-slate-400 uppercase">
                <tr>
                  <th className="py-2 pr-4">ID</th>
                  <th className="py-2 pr-4">Fraud Type</th>
                  <th className="py-2 pr-4">Indicators</th>
                  <th className="py-2 pr-4">Risk</th>
                  <th className="py-2 pr-4">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80">
                {data.nodes.map((node) => (
                  <tr key={node.id}>
                    <td className="py-2 pr-4 font-mono">{node.id}</td>
                    <td className="py-2 pr-4">{node.fraud_type}</td>
                    <td className="py-2 pr-4">{node.indicator_count}</td>
                    <td className="py-2 pr-4">{node.overall_risk.toFixed(1)}%</td>
                    <td className="py-2 pr-4">
                      <VerifyBadge status={node.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </main>
  );
}
