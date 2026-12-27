"use client";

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
  );
}
