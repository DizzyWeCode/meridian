import type { SVGProps } from "react";

// Minimal inline icon set — no icon dependency, no remote assets.
// Every icon is decorative (aria-hidden); labels live in the text around them.

type IconProps = SVGProps<SVGSVGElement> & { size?: number };

function base({ size = 14, ...props }: IconProps) {
  return {
    width: size,
    height: size,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.8,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
    "aria-hidden": true as const,
    focusable: false as const,
    ...props,
  };
}

export function IconSearch(props: IconProps) {
  return (
    <svg {...base(props)}>
      <circle cx="11" cy="11" r="7" />
      <path d="m20 20-3.5-3.5" />
    </svg>
  );
}

export function IconClose(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M6 6l12 12M18 6L6 18" />
    </svg>
  );
}

export function IconChevronDown(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="m6 9 6 6 6-6" />
    </svg>
  );
}

export function IconChevronRight(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="m9 6 6 6-6 6" />
    </svg>
  );
}

export function IconCopy(props: IconProps) {
  return (
    <svg {...base(props)}>
      <rect x="9" y="9" width="11" height="11" rx="2" />
      <path d="M5 15V5a2 2 0 0 1 2-2h10" />
    </svg>
  );
}

export function IconCheck(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="m5 13 4 4L19 7" />
    </svg>
  );
}

export function IconAlert(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M12 3 2.5 20h19L12 3Z" />
      <path d="M12 9v5" />
      <path d="M12 17.5v.01" />
    </svg>
  );
}

export function IconShieldBreach(props: IconProps) {
  // Distinctive mark for taint C — used alongside the word "breach"
  // so the badge never relies on colour alone.
  return (
    <svg {...base(props)}>
      <path d="M12 3 4.5 6v6c0 4.5 3.2 7.9 7.5 9 4.3-1.1 7.5-4.5 7.5-9V6L12 3Z" />
      <path d="M12 8v4" />
      <path d="M12 15.5v.01" />
    </svg>
  );
}

export function IconExternal(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M14 4h6v6" />
      <path d="M20 4 11 13" />
      <path d="M19 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5" />
    </svg>
  );
}

export function IconTor(props: IconProps) {
  // Onion mark — three stacked arcs, distinct from the clearnet glyph.
  return (
    <svg {...base(props)}>
      <path d="M12 3c-4.4 0-8 3.6-8 8 0 3.3 2 6.2 5 7.4V21l3-2 3 2v-2.6c3-1.2 5-4.1 5-7.4 0-4.4-3.6-8-8-8Z" />
      <circle cx="12" cy="11" r="2.2" />
    </svg>
  );
}

export function IconBell(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M6 9a6 6 0 1 1 12 0c0 4 1.5 5.5 1.5 5.5h-15S6 13 6 9Z" />
      <path d="M10 18.5a2 2 0 0 0 4 0" />
    </svg>
  );
}

export function IconCommand(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M9 6a3 3 0 1 0-3 3h12a3 3 0 1 0-3-3v12a3 3 0 1 0 3-3H6a3 3 0 1 0 3 3V6Z" />
    </svg>
  );
}

export function IconSort(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M8 5v14M8 5 5 8M8 5l3 3" />
      <path d="M16 19V5M16 19l-3-3M16 19l3-3" />
    </svg>
  );
}

export function IconChart(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M4 19h16" />
      <path d="M7 15v-4M12 15V7M17 15v-7" />
    </svg>
  );
}

export type IconName =
  | "search"
  | "close"
  | "chevronDown"
  | "chevronRight"
  | "copy"
  | "check"
  | "alert"
  | "shield"
  | "external"
  | "tor"
  | "bell"
  | "command"
  | "sort"
  | "chart";

const ICON_MAP: Record<IconName, (props: IconProps) => React.ReactElement> = {
  search: IconSearch,
  close: IconClose,
  chevronDown: IconChevronDown,
  chevronRight: IconChevronRight,
  copy: IconCopy,
  check: IconCheck,
  alert: IconAlert,
  shield: IconShieldBreach,
  external: IconExternal,
  tor: IconTor,
  bell: IconBell,
  command: IconCommand,
  sort: IconSort,
  chart: IconChart,
};

export function Icon({ name, ...props }: IconProps & { name: IconName }) {
  const Component = ICON_MAP[name];
  return <Component {...props} />;
}
