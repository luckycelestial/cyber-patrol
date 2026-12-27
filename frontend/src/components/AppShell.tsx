"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Database,
  FileSpreadsheet,
  FileText,
  Globe,
  LayoutDashboard,
  Loader2,
  Menu,
  Network,
  Search,
  Settings,
  Shield,
  ShieldCheck,
  Trash2,
  UserCircle2,
  X,
} from "lucide-react";
import { useTraceGrid } from "@/lib/store";
import { getTranslation } from "@/lib/i18n";

type NavGroupKey = "main" | "intelligence" | "review";

interface NavItem {
  href: string;
  labelEn: string;
  labelTa: string;
  icon: React.ComponentType<{ className?: string }>;
  group: NavGroupKey;
  matchPrefixes: string[];
}

const NAV_ITEMS: NavItem[] = [
  // MAIN
  {
    href: "/",
    labelEn: "Overview",
    labelTa: "மேலோட்டம்",
    icon: LayoutDashboard,
    group: "main",
    matchPrefixes: ["/"],
  },
  {
    href: "/upload",
    labelEn: "Complaints",
    labelTa: "புகார்கள்",
    icon: FileSpreadsheet,
    group: "main",
    matchPrefixes: ["/upload"],
  },
  {
    href: "/investigate",
    labelEn: "Investigations",
    labelTa: "விசாரணைகள்",
    icon: Globe,
    group: "main",
    matchPrefixes: ["/investigate", "/indicators", "/payments", "/monitoring"],
  },
  // INTELLIGENCE
  {
    href: "/clusters",
    labelEn: "Intelligence Graph",
    labelTa: "நுண்ணறிவு வரைபடம்",
    icon: Network,
    group: "intelligence",
    matchPrefixes: ["/clusters"],
  },
  // REVIEW
  {
    href: "/verify",
    labelEn: "Review & Evidence",
    labelTa: "மதிப்பாய்வு & ஆதாரம்",
    icon: ShieldCheck,
    group: "review",
    matchPrefixes: ["/verify", "/evidence"],
  },
  {
    href: "/reports",
    labelEn: "Reports",
    labelTa: "அறிக்கைகள்",
    icon: FileText,
    group: "review",
    matchPrefixes: ["/reports"],
  },
];

const GROUP_LABELS: Record<NavGroupKey, { en: string; ta: string }> = {
  main: { en: "MAIN", ta: "முதன்மை" },
  intelligence: { en: "INTELLIGENCE", ta: "நுண்ணறிவு" },
  review: { en: "REVIEW", ta: "மதிப்பாய்வு" },
};

const GROUP_ORDER: NavGroupKey[] = ["main", "intelligence", "review"];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const {
    lang,
    setLang,
    connectionState,
    loadingDemo,
    loadDemoDataset,
    clearSession,
    globalSearch,
    setGlobalSearch,
  } = useTraceGrid();

  const t = getTranslation(lang);
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);

  const isNavActive = (item: NavItem) => {
    if (item.href === "/") return pathname === "/";
    return item.matchPrefixes.some((p) => pathname === p || pathname.startsWith(`${p}/`));
  };

  const currentTitle = useMemo(() => {
    if (pathname.startsWith("/settings")) return lang === "ta" ? "அமைப்புகள்" : "Settings";
    const found = NAV_ITEMS.find(isNavActive);
    if (!found) return lang === "ta" ? "மேலோட்டம்" : "Overview";
    return lang === "ta" ? found.labelTa : found.labelEn;
  }, [pathname, lang]);

  const handleGlobalSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!globalSearch.trim()) return;
    router.push("/investigate?tab=indicators");
  };

  const connDisplay = useMemo(() => {
    switch (connectionState) {
      case "connected":
        return {
          label: t.topbar.connected,
          cls: "border-status-success-border bg-status-success-bg text-status-success",
          icon: CheckCircle2,
          spin: false,
        };
      case "data_unavailable":
        return {
          label: t.topbar.unavailable,
          cls: "border-status-warning-border bg-status-warning-bg text-status-warning",
          icon: AlertTriangle,
          spin: false,
        };
      case "failed":
        return {
          label: t.topbar.failed,
          cls: "border-status-critical-border bg-status-critical-bg text-status-critical",
          icon: AlertCircle,
          spin: false,
        };
      default:
        return {
          label: t.topbar.connecting,
          cls: "border-hairline bg-slate-50 text-ink-secondary",
          icon: Loader2,
          spin: true,
        };
    }
  }, [connectionState, t]);

  const ConnIcon = connDisplay.icon;

  const renderSidebarContent = (isMobile = false) => {
    const isNarrow = collapsed && !isMobile;
    return (
      <div className="flex h-full flex-col bg-navy text-slate-200">
        {/* Brand Header */}
        <div
          className={`flex h-16 items-center border-b border-white/10 ${
            isNarrow ? "justify-center px-2" : "justify-between px-5"
          }`}
        >
          <Link
            href="/"
            onClick={() => isMobile && setMobileOpen(false)}
            className="flex items-center gap-3 overflow-hidden"
            title={isNarrow ? "TraceGrid" : undefined}
          >
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-brand text-white">
              <Shield className="h-4 w-4" aria-hidden="true" />
            </div>
            {!isNarrow && (
              <span className="truncate text-[15px] font-semibold tracking-wider text-white">
                TRACEGRID
              </span>
            )}
          </Link>
          {isMobile && (
            <button
              type="button"
              onClick={() => setMobileOpen(false)}
              className="rounded-lg p-1.5 text-slate-300 hover:bg-white/10 hover:text-white"
              aria-label="Close navigation menu"
            >
              <X className="h-5 w-5" />
            </button>
          )}
        </div>

        {/* Clean 6-item Navigation */}
        <nav className="flex-1 overflow-y-auto px-3 py-5" aria-label="Main navigation">
          <div className="space-y-6">
            {GROUP_ORDER.map((groupKey) => {
              const items = NAV_ITEMS.filter((i) => i.group === groupKey);
              return (
                <div key={groupKey}>
                  {!isNarrow && (
                    <div className="mb-2 px-3 text-[11px] font-medium tracking-wider text-slate-400">
                      {lang === "ta" ? GROUP_LABELS[groupKey].ta : GROUP_LABELS[groupKey].en}
                    </div>
                  )}
                  <ul className="space-y-1">
                    {items.map((item) => {
                      const Icon = item.icon;
                      const active = isNavActive(item);
                      const label = lang === "ta" ? item.labelTa : item.labelEn;
                      return (
                        <li key={item.href}>
                          <Link
                            href={item.href}
                            onClick={() => isMobile && setMobileOpen(false)}
                            title={isNarrow ? label : undefined}
                            aria-current={active ? "page" : undefined}
                            className={`flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
                              active
                                ? "bg-brand text-white"
                                : "text-slate-200 hover:bg-navy-hover hover:text-white"
                            } ${isNarrow ? "justify-center px-2" : ""}`}
                          >
                            <Icon className="h-[18px] w-[18px] shrink-0" aria-hidden="true" />
                            {!isNarrow && <span className="truncate">{label}</span>}
                          </Link>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              );
            })}
          </div>
        </nav>

        {/* Bottom: Settings + Collapse Sidebar */}
        <div className="space-y-1 border-t border-white/10 p-3">
          <Link
            href="/settings"
            onClick={() => isMobile && setMobileOpen(false)}
            title={isNarrow ? "Settings" : undefined}
            aria-current={pathname.startsWith("/settings") ? "page" : undefined}
            className={`flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
              pathname.startsWith("/settings")
                ? "bg-brand text-white"
                : "text-slate-300 hover:bg-navy-hover hover:text-white"
            } ${isNarrow ? "justify-center px-2" : ""}`}
          >
            <Settings className="h-[18px] w-[18px] shrink-0" aria-hidden="true" />
            {!isNarrow && <span>{lang === "ta" ? "அமைப்புகள்" : "Settings"}</span>}
          </Link>

          {!isMobile && (
            <button
              type="button"
              onClick={() => setCollapsed((v) => !v)}
              className={`flex w-full items-center gap-3 rounded-lg px-3 py-2 text-xs font-medium text-slate-400 transition-colors hover:bg-navy-hover hover:text-white ${
                isNarrow ? "justify-center px-2" : ""
              }`}
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            >
              {collapsed ? (
                <ChevronRight className="h-4 w-4" aria-hidden="true" />
              ) : (
                <>
                  <ChevronLeft className="h-4 w-4" aria-hidden="true" />
                  <span>Collapse Sidebar</span>
                </>
              )}
            </button>
          )}
        </div>
      </div>
    );
  };

  return (
    <div className="min-h-screen bg-canvas text-ink">
      {/* Desktop sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-30 hidden transition-[width] duration-200 lg:block ${
          collapsed ? "w-[68px]" : "w-60"
        }`}
      >
        {renderSidebarContent(false)}
      </aside>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true">
          <div
            className="fixed inset-0 bg-slate-900/50"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
          <aside className="fixed inset-y-0 left-0 z-50 w-64 max-w-[85vw] shadow-xl">
            {renderSidebarContent(true)}
          </aside>
        </div>
      )}

      {/* Main wrapper */}
      <div
        className={`flex min-h-screen flex-col transition-[padding-left] duration-200 ${
          collapsed ? "lg:pl-[68px]" : "lg:pl-60"
        }`}
      >
        {/* Minimal Top Bar */}
        <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b border-hairline bg-surface px-5 sm:px-6 lg:px-8">
          <button
            type="button"
            onClick={() => setMobileOpen(true)}
            className="rounded-lg p-2 text-ink-secondary hover:bg-slate-100 hover:text-ink lg:hidden"
            aria-label="Open navigation menu"
          >
            <Menu className="h-5 w-5" />
          </button>

          {/* Breadcrumb */}
          <nav aria-label="Breadcrumb" className="min-w-0 flex items-center gap-2 text-sm text-ink-secondary">
            <Link href="/" className="hidden hover:text-ink sm:inline">
              TraceGrid
            </Link>
            <span aria-hidden="true" className="hidden text-ink-muted sm:inline">
              /
            </span>
            <span className="truncate font-medium text-ink">{currentTitle}</span>
          </nav>

          {/* Global Search */}
          <form
            onSubmit={handleGlobalSearchSubmit}
            className="relative ml-auto hidden w-64 md:block xl:w-72"
          >
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted"
              aria-hidden="true"
            />
            <input
              type="search"
              value={globalSearch}
              onChange={(e) => setGlobalSearch(e.target.value)}
              placeholder="Search domains, indicators..."
              aria-label="Search domains and indicators"
              className="w-full rounded-lg border border-hairline bg-canvas py-1.5 pl-9 pr-3 text-sm text-ink placeholder:text-ink-muted focus:border-brand focus:bg-surface focus:outline-none focus:ring-2 focus:ring-brand/20"
            />
          </form>

          {/* Connection status */}
          <Link
            href="/settings"
            className={`hidden items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium sm:inline-flex ${connDisplay.cls}`}
            title="View backend endpoint diagnostics"
          >
            <ConnIcon
              className={`h-3.5 w-3.5 ${connDisplay.spin ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            <span>{connDisplay.label}</span>
          </Link>

          {/* Language toggle */}
          <div className="flex items-center rounded-lg border border-hairline bg-canvas p-0.5 text-xs font-medium">
            <button
              type="button"
              onClick={() => setLang("en")}
              className={`rounded-md px-2 py-1 transition-colors ${
                lang === "en" ? "bg-navy text-white" : "text-ink-secondary hover:text-ink"
              }`}
              aria-pressed={lang === "en"}
            >
              EN
            </button>
            <button
              type="button"
              onClick={() => setLang("ta")}
              className={`rounded-md px-2 py-1 transition-colors ${
                lang === "ta" ? "bg-navy text-white" : "text-ink-secondary hover:text-ink"
              }`}
              aria-pressed={lang === "ta"}
              title="Tamil interface"
            >
              தமிழ்
            </button>
          </div>

          {/* Profile Menu */}
          <div className="relative">
            <button
              type="button"
              onClick={() => setProfileOpen((v) => !v)}
              className="flex items-center gap-2 rounded-lg border border-hairline bg-surface p-1.5 text-xs font-medium text-ink hover:bg-slate-50"
              aria-label="Account and dataset options"
              aria-expanded={profileOpen}
              aria-haspopup="menu"
            >
              <UserCircle2 className="h-4 w-4 text-navy" aria-hidden="true" />
            </button>
            {profileOpen && (
              <>
                <div
                  className="fixed inset-0 z-10"
                  onClick={() => setProfileOpen(false)}
                  aria-hidden="true"
                />
                <div
                  role="menu"
                  className="absolute right-0 z-20 mt-2 w-60 rounded-[14px] border border-hairline bg-surface p-2 shadow-elevated"
                >
                  <div className="border-b border-hairline px-3 py-2">
                    <div className="text-sm font-medium text-ink">{t.topbar.investigator}</div>
                    <div className="text-xs text-ink-secondary">{t.topbar.officerRole}</div>
                  </div>
                  <div className="mt-1 space-y-0.5">
                    <button
                      type="button"
                      disabled={loadingDemo}
                      onClick={async () => {
                        await loadDemoDataset();
                        setProfileOpen(false);
                      }}
                      className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-xs font-medium text-ink hover:bg-slate-50 disabled:opacity-50"
                    >
                      <Database className="h-4 w-4 text-brand" aria-hidden="true" />
                      {loadingDemo ? t.common.loading : "Load Demo Dataset"}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        clearSession();
                        setProfileOpen(false);
                      }}
                      className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-xs font-medium text-status-critical hover:bg-status-critical-bg"
                    >
                      <Trash2 className="h-4 w-4" aria-hidden="true" />
                      {t.topbar.clearSession}
                    </button>
                    <Link
                      href="/settings"
                      onClick={() => setProfileOpen(false)}
                      className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-xs font-medium text-ink hover:bg-slate-50"
                    >
                      <Settings className="h-4 w-4 text-ink-secondary" aria-hidden="true" />
                      Settings
                    </Link>
                  </div>
                </div>
              </>
            )}
          </div>
        </header>

        {/* Main Content */}
        <main className="mx-auto w-full max-w-[1380px] flex-1 px-5 py-7 sm:px-6 lg:px-8">
          {children}
        </main>

        {/* Minimal Footer */}
        <footer className="border-t border-hairline bg-surface px-5 py-3 text-xs text-ink-secondary sm:px-6 lg:px-8">
          <div className="mx-auto flex max-w-[1380px] flex-col gap-1 sm:flex-row sm:items-center sm:justify-between">
            <span>{t.prototypeNotice}</span>
            <span className="text-ink-muted">{t.aiDisclaimer}</span>
          </div>
        </footer>
      </div>
    </div>
  );
}
