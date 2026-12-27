"use client";

import React, { Suspense, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Activity,
  AlertTriangle,
  CreditCard,
  Globe,
  Info,
  RefreshCw,
  ScanSearch,
  Search,
  Server,
  ShieldAlert,
} from "lucide-react";
import { triggerMonitorRescan } from "@/lib/api";
import { useTraceGrid } from "@/lib/store";
import {
  DEMO_BLACKLIST_DOMAINS,
  DEMO_WEBSITE_SNAPSHOTS,
  type WebsiteInvestigationSample,
} from "@/lib/demoData";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { CloakingDiff } from "@/components/CloakingDiff";
import { ReviewPanel } from "@/components/ReviewPanel";
import { CopyButton } from "@/components/CopyButton";
import { IndicatorsPanel } from "@/components/workspaces/IndicatorsPanel";
import { PaymentsPanel } from "@/components/workspaces/PaymentsPanel";
import { MonitoringPanel } from "@/components/workspaces/MonitoringPanel";

type WorkspaceTab = "website" | "indicators" | "payments" | "monitoring";
type SubTab = "overview" | "inspection" | "domain" | "threat";

function extractDomain(raw: string): string {
  const cleaned = raw.trim().replace(/^hxxps?:\/\//i, "https://").replaceAll("[.]", ".");
  if (!cleaned) return "";
  try {
    const withProto = /^https?:\/\//i.test(cleaned) ? cleaned : `https://${cleaned}`;
    return new URL(withProto).hostname.toLowerCase();
  } catch {
    return cleaned.split("/")[0].toLowerCase();
  }
}

function InvestigateInner() {
  const params = useSearchParams();
  const router = useRouter();
  const {
    complaints,
    monitorAlerts,
    lastRescanResults,
    setRescanResults,
    demoModeActive,
  } = useTraceGrid();

  const rawTab = params.get("tab");
  const initialTab: WorkspaceTab =
    rawTab === "indicators" || rawTab === "payments" || rawTab === "monitoring"
      ? rawTab
      : "website";
  const initialUrl = params.get("url") || "";

  const [workspaceTab, setWorkspaceTab] = useState<WorkspaceTab>(initialTab);
  const [inputUrl, setInputUrl] = useState(initialUrl);
  const [activeDomain, setActiveDomain] = useState<string>(extractDomain(initialUrl));
  const [subTab, setSubTab] = useState<SubTab>("overview");
  const [rescanning, setRescanning] = useState(false);
  const [rescanMsg, setRescanMsg] = useState<string | null>(null);

  useEffect(() => {
    setWorkspaceTab(initialTab);
  }, [initialTab]);

  useEffect(() => {
    const u = params.get("url");
    if (u) {
      setInputUrl(u);
      setActiveDomain(extractDomain(u));
      setWorkspaceTab("website");
    }
  }, [params]);

  const switchWorkspaceTab = (next: WorkspaceTab) => {
    setWorkspaceTab(next);
    const query = next === "website" ? "/investigate" : `/investigate?tab=${next}`;
    router.replace(query, { scroll: false });
  };

  const discoveredDomains = useMemo(() => {
    const set = new Set<string>();
    for (const c of complaints) {
      for (const ind of c.indicators) {
        if (ind.type === "url") set.add(extractDomain(ind.value));
        if (ind.type === "domain") set.add(ind.value.toLowerCase());
      }
    }
    for (const r of lastRescanResults) set.add(r.target_id.toLowerCase());
    return Array.from(set).filter(Boolean);
  }, [complaints, lastRescanResults]);

  const liveMonitorMatch = useMemo(
    () => lastRescanResults.find((r) => r.target_id.toLowerCase() === activeDomain),
    [lastRescanResults, activeDomain]
  );

  const relatedComplaints = useMemo(() => {
    if (!activeDomain) return [];
    return complaints.filter(
      (c) =>
        c.complaint.narrative.toLowerCase().includes(activeDomain) ||
        c.indicators.some((ind) => ind.value.toLowerCase().includes(activeDomain))
    );
  }, [complaints, activeDomain]);

  const demoSnap: WebsiteInvestigationSample | undefined = useMemo(
    () => (activeDomain ? DEMO_WEBSITE_SNAPSHOTS[activeDomain] : undefined),
    [activeDomain]
  );

  const handleInvestigate = (e: React.FormEvent) => {
    e.preventDefault();
    const dom = extractDomain(inputUrl);
    if (!dom) return;
    setActiveDomain(dom);
    setSubTab("overview");
  };

  const handleLiveRescan = async () => {
    setRescanning(true);
    setRescanMsg(null);
    try {
      const resp = await triggerMonitorRescan();
      setRescanResults(resp.results, new Date().toISOString());
      setRescanMsg(`Re-scanned ${resp.rescanned} monitored domain(s) via live backend.`);
    } catch (err) {
      setRescanMsg(err instanceof Error ? err.message : "Failed to run live re-scan.");
    } finally {
      setRescanning(false);
    }
  };

  const blacklistStatus: "Confirmed Match" | "Reported" | "Suspected" | "Not Found" | "Unknown" =
    liveMonitorMatch?.blacklisted
      ? "Confirmed Match"
      : demoSnap
      ? demoSnap.blacklist_status
      : DEMO_BLACKLIST_DOMAINS.has(activeDomain) && demoModeActive
      ? "Confirmed Match"
      : relatedComplaints.length > 0
      ? "Reported"
      : "Unknown";

  const statusTone =
    blacklistStatus === "Confirmed Match"
      ? "critical"
      : blacklistStatus === "Reported" || blacklistStatus === "Suspected"
      ? "warning"
      : blacklistStatus === "Not Found"
      ? "success"
      : "neutral";

  const TABS: {
    id: WorkspaceTab;
    label: string;
    icon: React.ComponentType<{ className?: string }>;
    count?: number;
  }[] = [
    { id: "website", label: "Website & Domain", icon: Globe },
    { id: "indicators", label: "Indicators", icon: ScanSearch },
    { id: "payments", label: "Payment Intelligence", icon: CreditCard },
    {
      id: "monitoring",
      label: "Monitoring",
      icon: Activity,
      count: monitorAlerts.length > 0 ? monitorAlerts.length : undefined,
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Investigations"
        subtitle="Inspect suspicious websites, extracted indicators, payment identifiers and live domain monitoring in one workspace."
        badge={
          demoModeActive ? (
            <span className="inline-flex items-center rounded-md border border-hairline bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-ink-secondary">
              Demo Dataset
            </span>
          ) : undefined
        }
      />

      {/* Consolidated Investigation Tabs */}
      <div
        className="flex flex-wrap gap-1 border-b border-hairline"
        role="tablist"
        aria-label="Investigation sections"
      >
        {TABS.map(({ id, label, icon: Icon, count }) => {
          const active = workspaceTab === id;
          return (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => switchWorkspaceTab(id)}
              className={`inline-flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-medium transition-colors ${
                active
                  ? "border-brand text-brand"
                  : "border-transparent text-ink-secondary hover:text-ink"
              }`}
            >
              <Icon className="h-4 w-4" aria-hidden="true" />
              <span>{label}</span>
              {count !== undefined && (
                <span className="rounded bg-status-critical-bg px-1.5 py-0.5 text-[11px] font-semibold text-status-critical">
                  {count}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {workspaceTab === "indicators" && <IndicatorsPanel />}
      {workspaceTab === "payments" && <PaymentsPanel />}
      {workspaceTab === "monitoring" && <MonitoringPanel />}

      {workspaceTab === "website" && (
        <div className="space-y-6">
          {/* Domain / URL Lookup */}
          <section className="tg-card p-5">
            <form onSubmit={handleInvestigate} className="flex flex-col gap-3 sm:flex-row">
              <div className="relative flex-1">
                <Search
                  className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted"
                  aria-hidden="true"
                />
                <label htmlFor="investigate-url" className="sr-only">
                  Enter URL or domain to investigate
                </label>
                <input
                  id="investigate-url"
                  type="text"
                  value={inputUrl}
                  onChange={(e) => setInputUrl(e.target.value)}
                  placeholder="Enter suspicious URL or domain (e.g. kyc-alert-portal.example)"
                  className="tg-input pl-9 font-mono text-xs"
                />
              </div>
              <div className="flex gap-2">
                <button type="submit" className="tg-btn-primary shrink-0 text-xs">
                  <Globe className="h-4 w-4" aria-hidden="true" />
                  Inspect Domain
                </button>
                <button
                  type="button"
                  onClick={handleLiveRescan}
                  disabled={rescanning}
                  className="tg-btn-secondary shrink-0 text-xs"
                  title="Run live monitored domain re-scan"
                >
                  <RefreshCw
                    className={`h-3.5 w-3.5 ${rescanning ? "animate-spin" : ""}`}
                    aria-hidden="true"
                  />
                  Re-scan
                </button>
              </div>
            </form>

            {rescanMsg && (
              <div className="mt-3 rounded-lg border border-status-info-border bg-status-info-bg px-3 py-2 text-xs text-status-info">
                {rescanMsg}
              </div>
            )}

            {discoveredDomains.length > 0 && (
              <div className="mt-3 flex flex-wrap items-center gap-1.5">
                <span className="text-xs text-ink-secondary">Domains in session:</span>
                {discoveredDomains.slice(0, 8).map((dom) => (
                  <button
                    key={dom}
                    type="button"
                    onClick={() => {
                      setInputUrl(`https://${dom}`);
                      setActiveDomain(dom);
                    }}
                    className={`rounded-lg border px-2.5 py-1 font-mono text-xs transition-colors ${
                      activeDomain === dom
                        ? "border-navy bg-navy text-white"
                        : "border-hairline bg-canvas text-ink hover:bg-slate-100"
                    }`}
                  >
                    {dom}
                  </button>
                ))}
              </div>
            )}
          </section>

          {!activeDomain ? (
            <section className="tg-card px-6 py-14 text-center">
              <Globe className="mx-auto h-9 w-9 text-ink-muted" aria-hidden="true" />
              <p className="mt-3 text-sm font-medium text-ink">
                Select a domain above or enter a URL to inspect
              </p>
              <p className="mx-auto mt-1 max-w-md text-xs text-ink-secondary">
                Inspect complaint cross-references, threat status, and live monitoring responses in
                one view.
              </p>
            </section>
          ) : (
            <div className="space-y-6">
              <div className="flex items-start gap-2.5 rounded-xl border border-status-info-border bg-status-info-bg px-4 py-3 text-xs text-status-info">
                <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <span>
                  Live screenshot, WHOIS registration, and SSL certificate endpoints are not exposed
                  by the current backend. Missing information is not proof of suspicious activity.
                </span>
              </div>

              <section className="tg-card p-6">
                <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2.5">
                      <h2 className="font-mono text-lg font-semibold text-ink break-all">
                        {activeDomain}
                      </h2>
                      <CopyButton text={activeDomain} />
                      <StatusBadge label={blacklistStatus} tone={statusTone} />
                    </div>
                    <p className="mt-1 text-xs text-ink-secondary">
                      Referenced in {relatedComplaints.length} complaint(s)
                      {liveMonitorMatch
                        ? ` • Last monitored scan: ${new Date(liveMonitorMatch.checked_at).toLocaleString("en-IN")}`
                        : ""}
                    </p>
                  </div>
                  <Link
                    href={`/reports?target=${encodeURIComponent(activeDomain)}`}
                    className="tg-btn-secondary shrink-0 text-xs"
                  >
                    Draft Notice
                  </Link>
                </div>

                {/* Inner Technical Sub-tabs */}
                <div className="mt-5 flex flex-wrap gap-1 border-b border-hairline" role="tablist">
                  {(
                    [
                      { id: "overview", label: "Overview", icon: Globe },
                      { id: "inspection", label: "Website Inspection", icon: Search },
                      { id: "domain", label: "Domain & Infrastructure Analysis", icon: Server },
                      { id: "threat", label: "Threat Intelligence", icon: ShieldAlert },
                    ] as { id: SubTab; label: string; icon: React.ComponentType<{ className?: string }> }[]
                  ).map(({ id, label, icon: Icon }) => (
                    <button
                      key={id}
                      type="button"
                      role="tab"
                      aria-selected={subTab === id}
                      onClick={() => setSubTab(id)}
                      className={`inline-flex items-center gap-1.5 border-b-2 px-3.5 py-2 text-xs font-medium transition-colors ${
                        subTab === id
                          ? "border-navy text-navy"
                          : "border-transparent text-ink-secondary hover:text-ink"
                      }`}
                    >
                      <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                      {label}
                    </button>
                  ))}
                </div>

                <div className="pt-5">
                  {subTab === "overview" && (
                    <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
                      <DetailField label="Entered Target" value={inputUrl || `https://${activeDomain}`} mono />
                      <DetailField label="Domain" value={activeDomain} mono />
                      <DetailField
                        label="Category"
                        value={
                          demoSnap?.category ||
                          relatedComplaints[0]?.classification.fraud_type.replaceAll("_", " ") ||
                          "Unclassified"
                        }
                      />
                      <DetailField
                        label="Final Redirected URL"
                        value={demoSnap?.final_url || liveMonitorMatch?.url || "Unavailable"}
                        mono
                      />
                      <DetailField
                        label="Investigation Status"
                        value={
                          liveMonitorMatch
                            ? `Monitored (HTTP ${liveMonitorMatch.status_code ?? "N/A"})`
                            : relatedComplaints.length > 0
                            ? "Referenced in Complaints"
                            : "Not Yet Scanned"
                        }
                      />
                      <DetailField
                        label="Related Complaints"
                        value={
                          relatedComplaints.length > 0
                            ? relatedComplaints.map((c) => c.complaint.id).join(", ")
                            : "None in session"
                        }
                        mono
                      />
                    </div>
                  )}

                  {subTab === "inspection" && (
                    <div className="space-y-4">
                      <CloakingDiff cloakingDetected={demoSnap?.cloaking_detected ?? false} />
                      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                        <DetailField
                          label="Availability"
                          value={
                            liveMonitorMatch
                              ? liveMonitorMatch.ip === "DNS_FAILURE"
                                ? "Unreachable (DNS_FAILURE)"
                                : `Responded (${liveMonitorMatch.ip})`
                              : demoSnap?.availability.replaceAll("_", " ").toUpperCase() || "Unknown"
                          }
                        />
                        <DetailField
                          label="HTTP Status"
                          value={
                            liveMonitorMatch?.status_code != null
                              ? String(liveMonitorMatch.status_code)
                              : demoSnap?.http_status != null
                              ? String(demoSnap.http_status)
                              : "Unavailable"
                          }
                        />
                      </div>
                      <p className="rounded-xl border border-dashed border-slate-300 bg-canvas p-5 text-center text-xs text-ink-secondary">
                        Live screenshot previews and raw DOM HTML are not exposed over HTTP by the
                        current backend.
                      </p>
                    </div>
                  )}

                  {subTab === "domain" && (
                    <div className="space-y-3">
                      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                        <DetailField
                          label="Resolved IP (Live Monitor)"
                          value={liveMonitorMatch?.ip || "Run Re-scan to query"}
                          mono
                        />
                        <DetailField label="Registrar" value="Unavailable (No WHOIS API)" />
                        <DetailField label="Domain Creation Date" value="Unavailable" />
                        <DetailField label="Domain Expiry Date" value="Unavailable" />
                        <DetailField label="Nameservers / DNS Records" value="Unavailable" />
                        <DetailField label="SSL / TLS Information" value="Unavailable" />
                      </div>
                    </div>
                  )}

                  {subTab === "threat" && (
                    <div className="space-y-4">
                      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                        <DetailField label="Blacklist Status" value={blacklistStatus} />
                        <DetailField
                          label="Source"
                          value={
                            liveMonitorMatch?.blacklisted
                              ? "SQLite blacklist via live monitor"
                              : demoSnap?.blacklist_source || "Not queried"
                          }
                        />
                      </div>
                      {demoSnap?.red_flags && demoSnap.red_flags.length > 0 && (
                        <div className="rounded-xl border border-status-warning-border bg-status-warning-bg p-4 text-xs">
                          <div className="flex items-center gap-1.5 font-semibold text-status-warning">
                            <AlertTriangle className="h-4 w-4" aria-hidden="true" />
                            <span>Noted Risk Signals</span>
                          </div>
                          <ul className="mt-2 list-disc space-y-1 pl-5 text-ink">
                            {demoSnap.red_flags.map((rf, i) => (
                              <li key={i}>{rf}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </section>

              <ReviewPanel
                targetId={activeDomain}
                currentStatus={relatedComplaints[0]?.verification_status ?? "pending"}
                aiFinding={
                  demoSnap?.category ||
                  relatedComplaints[0]?.classification.fraud_type.replaceAll("_", " ") ||
                  "Pending inspection"
                }
                aiReason={
                  demoSnap?.notes ||
                  relatedComplaints[0]?.classification.explanation ||
                  "Record investigator verdict for this domain."
                }
                sourceLabel={liveMonitorMatch ? "Live Monitor API" : "Domain Investigation"}
              />
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function DetailField({
  label,
  value,
  mono,
}: {
  label: string;
  value: string;
  mono?: boolean;
}) {
  return (
    <div className="rounded-xl border border-hairline bg-canvas p-3.5">
      <div className="text-xs text-ink-secondary">{label}</div>
      <div className={`mt-1 break-all text-sm text-ink ${mono ? "font-mono text-xs" : "font-medium"}`}>
        {value}
      </div>
    </div>
  );
}

export default function InvestigatePage() {
  return (
    <Suspense fallback={<div className="p-6 text-sm text-ink-secondary">Loading investigations...</div>}>
      <InvestigateInner />
    </Suspense>
  );
}
