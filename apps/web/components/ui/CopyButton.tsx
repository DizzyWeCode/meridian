"use client";

import { useState } from "react";
import { IconCheck, IconCopy } from "@/components/ui/Icon";

// Copy-to-clipboard button. Used for identifiers, hashes, URIs and paths —
// the console never opens external links itself (see ExternalLink).

export interface CopyButtonProps {
  value: string;
  label?: string;
  className?: string;
}

export function CopyButton({ value, label = "Copy", className = "" }: CopyButtonProps) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard blocked (insecure context): leave the button honest.
      setCopied(false);
    }
  }

  return (
    <button
      type="button"
      onClick={copy}
      title={`${label}: ${value}`}
      aria-label={`${label}: ${value}`}
      className={`inline-flex items-center gap-1 rounded border border-line px-1.5 py-0.5 text-xs text-muted transition-colors hover:border-line-strong hover:text-ink ${className}`}
    >
      {copied ? <IconCheck size={11} /> : <IconCopy size={11} />}
      <span>{copied ? "copied" : label}</span>
    </button>
  );
}
