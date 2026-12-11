"use client";

import { useMemo, useState, type ReactNode } from "react";
import { IconChevronDown, IconSort } from "@/components/ui/Icon";

// Dense data table: sortable headers (aria-sort), column visibility menu,
// 34px rows, tabular numerals. Purely presentational — rows come from hooks.

export interface Column<T> {
  key: string;
  header: ReactNode;
  cell: (row: T) => ReactNode;
  /** Sort by this value when the header is clicked. Omit to disable sorting. */
  sortValue?: (row: T) => string | number | null | undefined;
  defaultHidden?: boolean;
  align?: "left" | "right";
  width?: string;
  /** Header text used in the visibility menu when header is a node. */
  label?: string;
}

export interface DataTableProps<T> {
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  rowClassName?: (row: T) => string;
  onRowClick?: (row: T) => void;
  selectedKey?: string | null;
  empty?: ReactNode;
  caption?: string;
  className?: string;
}

type SortState = { key: string; dir: "asc" | "desc" } | null;

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  rowClassName,
  onRowClick,
  selectedKey,
  empty,
  caption,
  className = "",
}: DataTableProps<T>) {
  const [sort, setSort] = useState<SortState>(null);
  const [hidden, setHidden] = useState<Set<string>>(
    () => new Set(columns.filter((c) => c.defaultHidden).map((c) => c.key)),
  );
  const [menuOpen, setMenuOpen] = useState(false);

  const visible = useMemo(() => columns.filter((c) => !hidden.has(c.key)), [columns, hidden]);

  const sorted = useMemo(() => {
    if (!sort) return rows;
    const column = columns.find((c) => c.key === sort.key);
    if (!column?.sortValue) return rows;
    const factor = sort.dir === "asc" ? 1 : -1;
    return [...rows].sort((a, b) => {
      const av = column.sortValue!(a);
      const bv = column.sortValue!(b);
      if (av === bv) return 0;
      if (av === null || av === undefined) return 1; // nulls last
      if (bv === null || bv === undefined) return -1;
      if (typeof av === "number" && typeof bv === "number") return (av - bv) * factor;
      return String(av).localeCompare(String(bv)) * factor;
    });
  }, [rows, sort, columns]);

  function toggleSort(key: string) {
    setSort((current) => {
      if (current?.key !== key) return { key, dir: "asc" };
      if (current.dir === "asc") return { key, dir: "desc" };
      return null;
    });
  }

  function toggleColumn(key: string) {
    setHidden((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  if (rows.length === 0 && empty) {
    return <div className={className}>{empty}</div>;
  }

  return (
    <div className={`relative ${className}`}>
      <div className="flex items-center justify-between gap-2 pb-1.5">
        <p className="text-xs text-muted">
          {caption ?? `${rows.length} row${rows.length === 1 ? "" : "s"}`}
        </p>
        <div className="relative">
          <button
            type="button"
            onClick={() => setMenuOpen((v) => !v)}
            aria-expanded={menuOpen}
            aria-haspopup="menu"
            className="inline-flex items-center gap-1 rounded border border-line px-2 py-1 text-xs text-muted hover:border-line-strong hover:text-ink"
          >
            columns
            <IconChevronDown size={11} />
          </button>
          {menuOpen ? (
            <>
              <div className="fixed inset-0 z-20" onClick={() => setMenuOpen(false)} aria-hidden />
              <div
                role="menu"
                className="absolute right-0 z-30 mt-1 w-52 rounded-md border border-line bg-surface-2 p-2 shadow-[0_2px_8px_rgba(0,0,0,0.3)]"
              >
                {columns.map((column) => (
                  <label
                    key={column.key}
                    className="flex cursor-pointer items-center gap-2 rounded px-1.5 py-1 text-xs text-ink-dim hover:bg-surface-3"
                  >
                    <input
                      type="checkbox"
                      checked={!hidden.has(column.key)}
                      onChange={() => toggleColumn(column.key)}
                      className="accent-amber"
                    />
                    <span>{column.label ?? column.key}</span>
                  </label>
                ))}
              </div>
            </>
          ) : null}
        </div>
      </div>

      <div className="overflow-x-auto rounded-md border border-line">
        <table className="w-full border-collapse text-sm">
          {caption ? <caption className="sr-only">{caption}</caption> : null}
          <thead>
            <tr className="bg-surface-2">
              {visible.map((column) => {
                const isSorted = sort?.key === column.key;
                return (
                  <th
                    key={column.key}
                    scope="col"
                    style={column.width ? { width: column.width } : undefined}
                    aria-sort={isSorted ? (sort!.dir === "asc" ? "ascending" : "descending") : "none"}
                    className={`border-b border-line px-3 py-2 text-xs font-medium uppercase tracking-wide text-muted ${
                      column.align === "right" ? "text-right" : "text-left"
                    }`}
                  >
                    {column.sortValue ? (
                      <button
                        type="button"
                        onClick={() => toggleSort(column.key)}
                        className={`inline-flex items-center gap-1 uppercase tracking-wide hover:text-ink ${
                          isSorted ? "text-amber" : ""
                        }`}
                      >
                        {column.header}
                        <IconSort size={11} className={isSorted ? "opacity-100" : "opacity-40"} />
                      </button>
                    ) : (
                      column.header
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {sorted.map((row) => {
              const key = rowKey(row);
              const selected = selectedKey === key;
              return (
                <tr
                  key={key}
                  onClick={onRowClick ? () => onRowClick(row) : undefined}
                  onKeyDown={
                    onRowClick
                      ? (event) => {
                          if (event.key === "Enter") onRowClick(row);
                        }
                      : undefined
                  }
                  tabIndex={onRowClick ? 0 : undefined}
                  className={`h-9 border-b border-line/60 last:border-b-0 ${
                    onRowClick ? "cursor-pointer" : ""
                  } ${rowClassName ? rowClassName(row) : ""} ${
                    selected ? "bg-amber/10" : "hover:bg-surface-2"
                  }`}
                >
                  {visible.map((column) => (
                    <td
                      key={column.key}
                      className={`px-3 py-1.5 text-ink-dim ${
                        column.align === "right" ? "text-right" : "text-left"
                      }`}
                    >
                      {column.cell(row)}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
