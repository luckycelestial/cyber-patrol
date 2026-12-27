"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import {
  ChevronDown,
  ChevronRight,
  Database,
  Globe,
  Search,
  Upload,
} from "lucide-react";
import { useTraceGrid } from "@/lib/store";
import { getTranslation } from "@/lib/i18n";
import { parseExtendedIndicators } from "@/lib/demoData";
import { PageHeader } from "@/components/PageHeader";
import { CopyButton } from "@/components/CopyButton";
import { StatusBadge } from "@/components/StatusBadge";

type CategoryKey =
  | "all"
  | "url"
  | "domain"
  | "upi_id"
  | "phone"
  | "email"
  | "telegram"
  | "instagram"
  | "facebook"
  | "whatsapp"
  | "crypto";

interface UnifiedIndicator {
  id: string;
  category: Exclude<CategoryKey, "all">;
  value: string;
  sourceComplaintId: string;
  extractionSource: "backend_api" | "client_parsed";
  detail: string;
  isDemo: boolean;
}

const CATEGORY_LABELS: Record<CategoryKey, string> = {
  all: "All Categories",
  url: "Websites & URLs",
  domain: "Domains",
  upi_id: "Payment Identifiers (UPI)",
  phone: "Phone Numbers",
  email: "Email Addresses",
  telegram: "Telegram Identifiers",
  instagram: "Instagram Handles",
  facebook: "Facebook Profiles",
  whatsapp: "WhatsApp Identifiers",
  crypto: "Crypto Addresses",
};

export function IndicatorsPanel() {
  const { lang, complaints, globalSearch, loadDemoDataset, loadingDemo } = useTraceGrid();
  const t = getTranslation(lang);

  const [category, setCategory] = useState<CategoryKey>("all");
  const [search, setSearch] = useState("");
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const allIndicators = useMemo<UnifiedIndicator[]>(() => {
    const rows: UnifiedIndicator[] = [];
    for (const item of complaints) {
      const cid = item.complaint.id;
      const isDemo = item.origin === "demo_synthetic";
      const seenPerComplaint = new Set<string>();

      for (const ind of item.indicators) {
        const cat = ind.type as Exclude<CategoryKey, "all">;
        const key = `${cat}:${ind.value.toLowerCase()}`;
        if (seenPerComplaint.has(key)) continue;
        seenPerComplaint.add(key);
        rows.push({
          id: `${cid}-${key}`,
          category: cat,
          value: ind.value,
          sourceComplaintId: cid,
          extractionSource: "backend_api",
          detail: `Returned by POST /api/upload/ extractor (source: ${ind.source}, confidence: ${Math.round(ind.confidence * 100)}%).`,
          isDemo,
        });
      }

      const ext = parseExtendedIndicators(item.complaint.narrative);
      const pushExt = (cat: Exclude<CategoryKey, "all">, values: string[]) => {
        for (const v of values) {
          const key = `${cat}:${v.toLowerCase()}`;
          if (seenPerComplaint.has(key)) continue;
          seenPerComplaint.add(key);
          rows.push({
            id: `${cid}-${key}`,
            category: cat,
            value: v,
            sourceComplaintId: cid,
            extractionSource: "client_parsed",
            detail: "Parsed client-side from complaint narrative text for category grouping.",
            isDemo,
          });
        }
      };

      pushExt("domain", ext.domains);
      pushExt("email", ext.emails);
      pushExt("telegram", ext.telegram);
      pushExt("instagram", ext.instagram);
      pushExt("facebook", ext.facebook);
      pushExt("whatsapp", ext.whatsapp);
      pushExt("crypto", ext.crypto);
    }
    return rows;
  }, [complaints]);

  const counts = useMemo(() => {
    const map: Record<CategoryKey, number> = {
      all: allIndicators.length,
      url: 0,
      domain: 0,
      upi_id: 0,
      phone: 0,
      email: 0,
      telegram: 0,
      instagram: 0,
      facebook: 0,
      whatsapp: 0,
      crypto: 0,
    };
    for (const ind of allIndicators) {
      map[ind.category] += 1;
    }
    return map;
  }, [allIndicators]);

  const filtered = useMemo(() => {
    const q = (search || globalSearch).trim().toLowerCase();
    return allIndicators.filter((row) => {
      if (category !== "all" && row.category !== category) return false;
      if (!q) return true;
      return (
        row.value.toLowerCase().includes(q) ||
        row.sourceComplaintId.toLowerCase().includes(q) ||
        CATEGORY_LABELS[row.category].toLowerCase().includes(q)
      );
    });
  }, [allIndicators, category, search, globalSearch]);

  return (
    <div className="space-y-4">

      {/* Category Filter Strip */}
      <section aria-label="Filter by indicator category" className="mb-5 flex flex-wrap gap-2">
        {(Object.keys(CATEGORY_LABELS) as CategoryKey[]).map((key) => {
          const active = category === key;
          const cnt = counts[key];
          if (key !== "all" && cnt === 0 && complaints.length > 0 && !["instagram", "facebook", "telegram", "whatsapp", "email", "crypto"].includes(key)) {
            return null;
          }
          return (
            <button
              key={key}
              type="button"
              onClick={() => setCategory(key)}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition-colors ${
                active
                  ? "border-navy bg-navy text-white"
                  : "border-hairline bg-surface text-ink-secondary hover:bg-slate-50 hover:text-ink"
              }`}
            >
              <span>{CATEGORY_LABELS[key]}</span>
              <span
                className={`rounded px-1.5 py-0.5 text-[10px] ${
                  active ? "bg-white/20 text-white" : "bg-slate-100 text-ink-secondary"
                }`}
              >
                {cnt}
              </span>
            </button>
          );
        })}
      </section>

      <section className="tg-card overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-hairline px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-sm font-semibold text-navy">
              Extracted Indicators ({filtered.length})
            </h2>
            <p className="text-xs text-ink-secondary">
              URLs, UPI IDs and phones are returned by the backend extractor; domains and social
              handles are parsed client-side from complaint text for display.
            </p>
          </div>
          <div className="relative w-full sm:w-72">
            <Search
              className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted"
              aria-hidden="true"
            />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search indicator or complaint ID..."
              aria-label="Search indicators"
              className="tg-input py-1.5 pl-8 text-xs"
            />
          </div>
        </div>

        {filtered.length === 0 ? (
          <div className="px-6 py-12 text-center text-sm text-ink-secondary">
            {complaints.length === 0
              ? "No indicators extracted yet. Upload complaints to populate this table."
              : "No indicators found for the selected category or search query."}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full divide-y divide-hairline">
              <thead className="bg-slate-50">
                <tr>
                  <th className="tg-th w-8"></th>
                  <th className="tg-th">Category</th>
                  <th className="tg-th">Indicator Value</th>
                  <th className="tg-th">Source Complaint</th>
                  <th className="tg-th">Extraction Origin</th>
                  <th className="tg-th text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline bg-surface">
                {filtered.map((row) => {
                  const isExpanded = expandedId === row.id;
                  return (
                    <React.Fragment key={row.id}>
                      <tr className="hover:bg-slate-50">
                        <td className="tg-td w-8 pr-0">
                          <button
                            type="button"
                            onClick={() => setExpandedId(isExpanded ? null : row.id)}
                            aria-expanded={isExpanded}
                            aria-label={`Toggle details for ${row.value}`}
                            className="rounded p-1 text-ink-muted hover:bg-slate-200/60 hover:text-ink"
                          >
                            {isExpanded ? (
                              <ChevronDown className="h-4 w-4" />
                            ) : (
                              <ChevronRight className="h-4 w-4" />
                            )}
                          </button>
                        </td>
                        <td className="tg-td whitespace-nowrap">
                          <StatusBadge
                            label={CATEGORY_LABELS[row.category]}
                            tone={
                              row.category === "upi_id" || row.category === "crypto"
                                ? "warning"
                                : row.category === "url" || row.category === "domain"
                                ? "info"
                                : "neutral"
                            }
                          />
                        </td>
                        <td className="tg-td font-mono text-xs text-navy break-all">{row.value}</td>
                        <td className="tg-td whitespace-nowrap">
                          <Link
                            href="/upload"
                            className="font-mono text-xs font-medium text-brand hover:underline"
                          >
                            {row.sourceComplaintId}
                          </Link>
                        </td>
                        <td className="tg-td whitespace-nowrap">
                          <StatusBadge
                            label={
                              row.extractionSource === "backend_api"
                                ? "Backend Extractor"
                                : "Narrative Parse"
                            }
                            tone={row.extractionSource === "backend_api" ? "success" : "neutral"}
                            icon={row.extractionSource === "backend_api" ? "check" : "info"}
                          />
                        </td>
                        <td className="tg-td whitespace-nowrap text-right">
                          <div className="inline-flex items-center gap-1.5">
                            <CopyButton text={row.value} />
                            {(row.category === "url" || row.category === "domain") && (
                              <Link
                                href={`/investigate?url=${encodeURIComponent(row.value)}`}
                                className="inline-flex items-center gap-1 rounded border border-hairline px-2 py-1 text-[11px] font-medium text-brand hover:bg-brand-subtle"
                              >
                                <Globe className="h-3 w-3" aria-hidden="true" />
                                Investigate
                              </Link>
                            )}
                          </div>
                        </td>
                      </tr>
                      {isExpanded && (
                        <tr className="bg-canvas">
                          <td colSpan={6} className="px-6 py-3 text-xs text-ink-secondary">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span>{row.detail}</span>
                              <span className="font-mono text-[11px] text-ink-muted">
                                Complaint Ref: {row.sourceComplaintId}
                              </span>
                            </div>
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
