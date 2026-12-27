import React from "react";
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
      </body>
    </html>
  );
}
