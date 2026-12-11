import type { ComponentType, SVGProps } from "react";
import {
  IconAudit,
  IconApprovals,
  IconCases,
  IconDashboard,
  IconDls,
  IconEvidence,
  IconGraph,
  IconReports,
  IconRuns,
  IconSearch,
  IconSettings,
  IconTools,
} from "@/components/shell/IconNav";

// Sidebar information architecture is fixed by docs/03 §0 (exactly these 12
// entries, in this order). `chord` documents the `g …` keyboard shortcut.

export interface NavItem {
  key: string;
  label: string;
  href: string;
  chord?: string;
  group: "Investigation" | "Monitoring & Ops" | "Governance";
  icon: ComponentType<SVGProps<SVGSVGElement> & { size?: number }>;
  /** Pages that are honest placeholders for a later phase. */
  phase?: string;
}

export const NAV_ITEMS: NavItem[] = [
  { key: "dashboard", label: "Dashboard", href: "/", chord: "d", group: "Investigation", icon: IconDashboard },
  { key: "cases", label: "Cases", href: "/cases", chord: "c", group: "Investigation", icon: IconCases },
  { key: "search", label: "Search", href: "/search", chord: "s", group: "Investigation", icon: IconSearch },
  { key: "graph", label: "Graph", href: "/graph", chord: "l", group: "Investigation", icon: IconGraph, phase: "Phase 4" },
  { key: "evidence", label: "Evidence", href: "/evidence", chord: "e", group: "Investigation", icon: IconEvidence },
  { key: "dls", label: "DLS Watch", href: "/dls", chord: "w", group: "Monitoring & Ops", icon: IconDls, phase: "Phase 5" },
  { key: "approvals", label: "Approvals", href: "/approvals", chord: "a", group: "Monitoring & Ops", icon: IconApprovals },
  { key: "runs", label: "Runs", href: "/runs", chord: "r", group: "Monitoring & Ops", icon: IconRuns, phase: "Phase 6" },
  { key: "tools", label: "Tools", href: "/tools", chord: "t", group: "Monitoring & Ops", icon: IconTools },
  { key: "reports", label: "Reports", href: "/reports", group: "Governance", icon: IconReports, phase: "Phase 7" },
  { key: "audit", label: "Audit", href: "/audit", chord: "u", group: "Governance", icon: IconAudit },
  { key: "settings", label: "Settings", href: "/settings", group: "Governance", icon: IconSettings },
];

export const NAV_GROUPS: Array<{ label: NavItem["group"]; items: NavItem[] }> = [
  { label: "Investigation", items: NAV_ITEMS.filter((i) => i.group === "Investigation") },
  { label: "Monitoring & Ops", items: NAV_ITEMS.filter((i) => i.group === "Monitoring & Ops") },
  { label: "Governance", items: NAV_ITEMS.filter((i) => i.group === "Governance") },
];

/** `g` + key → href, for the global keyboard handler. */
export const CHORD_ROUTES: Record<string, string> = Object.fromEntries(
  NAV_ITEMS.filter((item) => item.chord).map((item) => [item.chord!, item.href]),
);
