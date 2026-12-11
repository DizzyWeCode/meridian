"use client";

import { useState } from "react";
import { CopyButton } from "@/components/ui/CopyButton";
import { IconExternal, IconTor } from "@/components/ui/Icon";

// External / onion links are NEVER opened by the page: no window.open(), no
// bare <a href> to clearnet or .onion destinations. The operator gets the URL
// as text, a copy button, and an "Open in Tor Browser" button that copies the
// link and points at the Tor address bar — the human performs the navigation.

export interface ExternalLinkProps {
  url: string;
  /** Show the full URL (default) or just the host. */
  mode?: "full" | "host";
  className?: string;
}

function hostOf(url: string): string {
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
}

export function ExternalLink({ url, mode = "full", className = "" }: ExternalLinkProps) {
  const [hint, setHint] = useState<string | null>(null);
  const display = mode === "host" ? hostOf(url) : url;
  const isOnion = /\.onion($|\/)/i.test(url) || url.includes(".onion");

  async function copyForTor() {
    try {
      await navigator.clipboard.writeText(url);
      setHint("Copied — paste into the Tor Browser address bar.");
    } catch {
      setHint("Clipboard unavailable — select and copy the link above.");
    }
    window.setTimeout(() => setHint(null), 4000);
  }

  return (
    <span className={`inline-flex flex-wrap items-center gap-1.5 ${className}`}>
      <span
        className="max-w-72 truncate font-mono text-xs text-cyan"
        title={url}
      >
        {display}
      </span>
      <CopyButton value={url} label="copy" />
      <button
        type="button"
        onClick={copyForTor}
        className="inline-flex items-center gap-1 rounded border border-line px-1.5 py-0.5 text-xs text-muted transition-colors hover:border-line-strong hover:text-ink"
        title={isOnion ? "Copy the onion address for Tor Browser" : "Copy the URL for Tor Browser"}
      >
        {isOnion ? <IconTor size={11} /> : <IconExternal size={11} />}
        open in Tor Browser
      </button>
      {hint ? (
        <span role="status" className="text-xs text-amber">
          {hint}
        </span>
      ) : null}
    </span>
  );
}
