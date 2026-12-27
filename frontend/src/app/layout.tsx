import React from "react";
<<<<<<< HEAD
import Link from "next/link";
import "./globals.css";

const NAV_ITEMS = [
  { href: "/", label: "Dashboard" },
  { href: "/upload", label: "Upload" },
  { href: "/verify", label: "Verify" },
  { href: "/clusters", label: "Clusters" },
  { href: "/settings", label: "Settings" },
];

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="bg-slate-950 text-slate-100 min-h-screen antialiased">
        <header className="border-b border-slate-800 bg-slate-950/90 backdrop-blur">
          <div className="max-w-6xl mx-auto px-8 py-4 flex flex-wrap items-center justify-between gap-4">
            <Link href="/" className="font-bold text-lg tracking-tight text-slate-100">
              Cyber-Patrol
            </Link>
            <nav className="flex flex-wrap items-center gap-4 text-sm text-slate-300">
              {NAV_ITEMS.map((item) => (
                <Link
                  key={item.href}
                  href={item.href}
                  className="hover:text-white transition-colors"
                >
                  {item.label}
                </Link>
              ))}
            </nav>
          </div>
        </header>
        {children}
=======
import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "./globals.css";
import { TraceGridProvider } from "@/lib/store";
import { AppShell } from "@/components/AppShell";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-inter",
  display: "swap",
});

export const metadata: Metadata = {
  title: "TraceGrid — Cyber Intelligence & Patrolling System",
  description:
    "AI-Powered Cybercrime Intelligence & Digital Patrolling Workstation (Hackathon Prototype — Tamil Nadu Police Hackathon 2026–2027).",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={inter.variable}>
      <body className="font-sans antialiased">
        <TraceGridProvider>
          <AppShell>{children}</AppShell>
        </TraceGridProvider>
>>>>>>> origin/ui-updates
      </body>
    </html>
  );
}
