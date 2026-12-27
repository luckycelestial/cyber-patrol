"use client";

import React, { useState } from "react";
import { Check, Copy } from "lucide-react";

interface CopyButtonProps {
  text: string;
  label?: string;
}

export function CopyButton({ text, label = "Copy" }: CopyButtonProps) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      // clipboard blocked
    }
  };

  return (
    <button
      type="button"
      onClick={handleCopy}
      className="inline-flex items-center gap-1 rounded border border-hairline bg-surface px-2 py-1 text-[11px] font-medium text-ink-secondary transition-colors hover:bg-slate-50 hover:text-ink"
      aria-label={copied ? "Copied" : `${label} ${text}`}
    >
      {copied ? (
        <>
          <Check className="h-3 w-3 text-status-success" aria-hidden="true" />
          <span className="text-status-success">Copied</span>
        </>
      ) : (
        <>
          <Copy className="h-3 w-3" aria-hidden="true" />
          <span>{label}</span>
        </>
      )}
    </button>
  );
}
