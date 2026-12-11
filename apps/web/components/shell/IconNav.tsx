import type { SVGProps } from "react";

// Navigation glyphs — inline SVG, decorative (aria-hidden), 15px default.

function base({ size = 15, ...props }: SVGProps<SVGSVGElement> & { size?: number }) {
  return {
    width: size,
    height: size,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.7,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
    "aria-hidden": true as const,
    focusable: false as const,
    ...props,
  };
}

export function IconDashboard(props: SVGProps<SVGSVGElement> & { size?: number }) {
  return (
    <svg {...base(props)}>
      <rect x="3" y="3" width="7.5" height="7.5" rx="1.5" />
      <rect x="13.5" y="3" width="7.5" height="4.5" rx="1.5" />
      <rect x="3" y="13.5" width="7.5" height="7.5" rx="1.5" />
      <rect x="13.5" y="10.5" width="7.5" height="10.5" rx="1.5" />
    </svg>
  );
}

export function IconCases(props: SVGProps<SVGSVGElement> & { size?: number }) {
  return (
    <svg {...base(props)}>
      <path d="M3 7a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Z" />
    </svg>
  );
}

export function IconGraph(props: SVGProps<SVGSVGElement> & { size?: number }) {
  return (
    <svg {...base(props)}>
      <circle cx="6" cy="6" r="2.5" />
      <circle cx="18" cy="7" r="2.5" />
      <circle cx="12" cy="18" r="2.5" />
      <path d="M8.2 7.4 10.4 16M16.4 9.1 13.6 16.2M8.4 6.4l7.1.5" />
    </svg>
  );
}

export function IconDls(props: SVGProps<SVGSVGElement> & { size?: number }) {
  return (
    <svg {...base(props)}>
      <circle cx="12" cy="12" r="8.5" />
      <circle cx="12" cy="12" r="4.5" />
      <path d="M12 12 18 6.5" />
      <path d="M12 3.5v2M20.5 12h-2M12 20.5v-2M3.5 12h2" />
    </svg>
  );
}

export function IconEvidence(props: SVGProps<SVGSVGElement> & { size?: number }) {
  return (
    <svg {...base(props)}>
      <rect x="3.5" y="4" width="17" height="5" rx="1.5" />
      <path d="M5 9v9a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V9" />
      <path d="M10 13h4" />
    </svg>
  );
}

export function IconSearchNav(props: SVGProps<SVGSVGElement> & { size?: number }) {
  return (
    <svg {...base(props)}>
      <circle cx="11" cy="11" r="7" />
      <path d="m20 20-3.5-3.5" />
    </svg>
  );
}

export const IconSearch = IconSearchNav;

export function IconApprovals(props: SVGProps<SVGSVGElement> & { size?: number }) {
  return (
    <svg {...base(props)}>
      <circle cx="12" cy="12" r="8.5" />
      <path d="m8.5 12 2.5 2.5 4.5-5" />
    </svg>
  );
}

export function IconTools(props: SVGProps<SVGSVGElement> & { size?: number }) {
  return (
    <svg {...base(props)}>
      <path d="M14.7 6.3a4 4 0 0 1 5.3 5.3L12 19.6a2.4 2.4 0 0 1-3.4-3.4l8-8Z" />
      <path d="M14.7 6.3 12.5 4.1a4 4 0 0 0-5.3 5.3l2.2 2.2" />
    </svg>
  );
}

export function IconRuns(props: SVGProps<SVGSVGElement> & { size?: number }) {
  return (
    <svg {...base(props)}>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M10 8.5v7l6-3.5-6-3.5Z" />
    </svg>
  );
}

export function IconReports(props: SVGProps<SVGSVGElement> & { size?: number }) {
  return (
    <svg {...base(props)}>
      <path d="M6 3.5h8.5L19 8v12.5a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1v-16a1 1 0 0 1 1-1Z" />
      <path d="M14 3.5V8H19" />
      <path d="M8.5 13h7M8.5 16.5h5" />
    </svg>
  );
}

export function IconAudit(props: SVGProps<SVGSVGElement> & { size?: number }) {
  return (
    <svg {...base(props)}>
      <path d="M4 6h16M4 12h16M4 18h10" />
      <circle cx="19" cy="18" r="2.5" />
    </svg>
  );
}

export function IconSettings(props: SVGProps<SVGSVGElement> & { size?: number }) {
  return (
    <svg {...base(props)}>
      <circle cx="12" cy="12" r="3" />
      <path d="M19.4 14.5a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1.03 1.56V21a2 2 0 1 1-4 0v-.11a1.7 1.7 0 0 0-1.11-1.56 1.7 1.7 0 0 0-1.87.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.7 1.7 0 0 0 .34-1.87 1.7 1.7 0 0 0-1.56-1.03H3a2 2 0 1 1 0-4h.11a1.7 1.7 0 0 0 1.56-1.11 1.7 1.7 0 0 0-.34-1.87l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.7 1.7 0 0 0 1.87.34H9a1.7 1.7 0 0 0 1-1.56V3a2 2 0 1 1 4 0v.11a1.7 1.7 0 0 0 1.03 1.56 1.7 1.7 0 0 0 1.87-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.7 1.7 0 0 0-.34 1.87V9c.28.63.9 1.05 1.59 1.06H21a2 2 0 1 1 0 4h-.11a1.7 1.7 0 0 0-1.49 1.44Z" />
    </svg>
  );
}
