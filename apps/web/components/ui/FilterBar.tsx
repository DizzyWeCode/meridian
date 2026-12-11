"use client";

import type { ReactNode } from "react";
import { IconSearch } from "@/components/ui/Icon";

// Filter bar: free-text query + select filters + removable filter chips.
// Controlled by the page; values map 1:1 onto API query params.

export interface FilterSelect {
  key: string;
  label: string;
  value: string;
  options: { value: string; label: string }[];
  onChange: (value: string) => void;
}

export interface FilterBarProps {
  query?: { value: string; onChange: (value: string) => void; placeholder?: string };
  selects?: FilterSelect[];
  /** Active filter chips (already applied), each removable. */
  chips?: { key: string; label: string; onRemove: () => void }[];
  children?: ReactNode;
  className?: string;
}

export function FilterBar({ query, selects = [], chips = [], children, className = "" }: FilterBarProps) {
  return (
    <div className={`flex flex-wrap items-center gap-2 ${className}`}>
      {query ? (
        <label className="relative flex-1 min-w-52">
          <span className="sr-only">{query.placeholder ?? "Filter"}</span>
          <IconSearch
            size={13}
            className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-muted"
          />
          <input
            type="search"
            value={query.value}
            onChange={(event) => query.onChange(event.target.value)}
            placeholder={query.placeholder ?? "Filter…"}
            className="w-full rounded-md border border-line bg-surface-2 py-1.5 pl-8 pr-3 text-sm text-ink placeholder:text-muted focus:border-cyan focus:outline-none"
          />
        </label>
      ) : null}

      {selects.map((select) => (
        <label key={select.key} className="flex items-center gap-1.5 text-xs text-muted">
          <span>{select.label}</span>
          <select
            value={select.value}
            onChange={(event) => select.onChange(event.target.value)}
            className="rounded-md border border-line bg-surface-2 px-2 py-1.5 text-sm text-ink focus:border-cyan focus:outline-none"
          >
            {select.options.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
      ))}

      {chips.map((chip) => (
        <button
          key={chip.key}
          type="button"
          onClick={chip.onRemove}
          className="inline-flex items-center gap-1 rounded-md border border-amber/50 bg-amber/10 px-2 py-0.5 text-xs text-amber hover:bg-amber/20"
          title="Remove filter"
        >
          {chip.label}
          <span aria-hidden>×</span>
          <span className="sr-only">remove filter</span>
        </button>
      ))}

      {children}
    </div>
  );
}
