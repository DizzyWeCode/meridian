'use client';

import * as React from 'react';
import cytoscape, { type Core, type ElementDefinition, type StylesheetStyle } from 'cytoscape';
import type { GraphEdge, GraphNode } from '@/lib/types';

export type GraphLayoutName = 'cose' | 'concentric' | 'breadthfirst' | 'grid';

export interface GraphCanvasProps {
  nodes: GraphNode[];
  edges: Array<GraphEdge & { source: string; target: string }>;
  selectedNodeId?: string | null;
  pathNodeIds?: string[];
  pathEdgeIds?: string[];
  layoutName?: GraphLayoutName;
  onLayoutChange?: (layout: GraphLayoutName) => void;
  onSelectNode?: (node: GraphNode | null) => void;
  onShiftSelectNode?: (node: GraphNode) => void;
  onExpandNode?: (node: GraphNode) => void;
  onBoxSelect?: (nodes: GraphNode[]) => void;
  expandingNodeId?: string | null;
}

const SHAPE_BY_TYPE: Record<string, string> = {
  person: 'ellipse',
  organization: 'round-rectangle',
  domain: 'diamond',
  email: 'tag',
  phone: 'round-tag',
  username: 'hexagon',
  ip: 'octagon',
  wallet: 'barrel',
  document: 'cut-rectangle',
  location: 'pentagon',
  social_account: 'vee',
  other: 'rectangle',
};

const COLOR_BY_RISK: Record<string, string> = {
  critical: '#ef4444',
  high: '#f5a524',
  medium: '#eab308',
  low: '#22c55e',
};

function predicateGroup(predicate: string | null | undefined): 'ownership' | 'comm' | 'tech' | 'victim' {
  const p = (predicate ?? '').toLowerCase();
  if (p === 'claimed_victim') return 'victim';
  if (p === 'owns' || p === 'registered' || p === 'uses_wallet') return 'ownership';
  if (p === 'resolves_to' || p === 'mirrors' || p === 'same_as') return 'tech';
  return 'comm';
}

function escapeXml(value: unknown): string {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;');
}

function escapeCsv(value: unknown): string {
  const s = String(value ?? '');
  if (s.includes(',') || s.includes('"') || s.includes('\n') || s.includes('\r')) {
    return `"${s.replace(/"/g, '""')}"`;
  }
  return s;
}

function triggerDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export function serializeGraphToGexf(
  nodes: GraphNode[],
  edges: Array<GraphEdge & { source: string; target: string }>,
): string {
  const lines: string[] = [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<gexf xmlns="http://www.gexf.net/1.2draft" version="1.2">',
    '  <meta lastmodifieddate="' + new Date().toISOString().slice(0, 10) + '">',
    '    <creator>MERIDIAN Console</creator>',
    '  </meta>',
    '  <graph mode="static" defaultedgetype="directed">',
    '    <attributes class="node">',
    '      <attribute id="0" title="type" type="string"/>',
    '      <attribute id="1" title="taint" type="string"/>',
    '      <attribute id="2" title="risk" type="string"/>',
    '      <attribute id="3" title="confidence" type="string"/>',
    '    </attributes>',
    '    <attributes class="edge">',
    '      <attribute id="0" title="predicate" type="string"/>',
    '      <attribute id="1" title="confidence" type="string"/>',
    '      <attribute id="2" title="taint" type="string"/>',
    '    </attributes>',
    '    <nodes>',
  ];

  for (const n of nodes) {
    const label = n.canonical_name ?? n.value_norm ?? n.id;
    lines.push(
      `      <node id="${escapeXml(n.id)}" label="${escapeXml(label)}">`,
      '        <attvalues>',
      `          <attvalue for="0" value="${escapeXml(n.type ?? 'other')}"/>`,
      `          <attvalue for="1" value="${escapeXml(n.taint ?? '')}"/>`,
      `          <attvalue for="2" value="${escapeXml(n.risk ?? '')}"/>`,
      `          <attvalue for="3" value="${escapeXml(n.confidence ?? '')}"/>`,
      '        </attvalues>',
      '      </node>',
    );
  }

  lines.push('    </nodes>', '    <edges>');
  for (const e of edges) {
    lines.push(
      `      <edge id="${escapeXml(e.id)}" source="${escapeXml(e.source)}" target="${escapeXml(e.target)}" label="${escapeXml(e.predicate ?? '')}">`,
      '        <attvalues>',
      `          <attvalue for="0" value="${escapeXml(e.predicate ?? '')}"/>`,
      `          <attvalue for="1" value="${escapeXml(e.confidence ?? '')}"/>`,
      `          <attvalue for="2" value="${escapeXml(e.taint ?? '')}"/>`,
      '        </attvalues>',
      '      </edge>',
    );
  }
  lines.push('    </edges>', '  </graph>', '</gexf>');
  return lines.join('\n');
}

export function serializeGraphToCsv(
  nodes: GraphNode[],
  edges: Array<GraphEdge & { source: string; target: string }>,
): string {
  const nameById = new Map(nodes.map((n) => [n.id, n.canonical_name ?? n.value_norm ?? n.id]));
  const header = [
    'edge_id',
    'source_id',
    'source_name',
    'predicate',
    'target_id',
    'target_name',
    'confidence',
    'taint',
    'valid_from',
    'valid_to',
    'observation_id',
  ].join(',');

  const rows = edges.map((e) =>
    [
      e.id,
      e.source,
      nameById.get(e.source) ?? e.source,
      e.predicate ?? '',
      e.target,
      nameById.get(e.target) ?? e.target,
      e.confidence ?? '',
      e.taint ?? '',
      e.valid_from ?? '',
      e.valid_to ?? '',
      e.observation_id ?? '',
    ]
      .map(escapeCsv)
      .join(','),
  );
  return [header, ...rows].join('\n');
}

const CYTOSCAPE_STYLE: StylesheetStyle[] = [
  {
    selector: 'node',
    style: {
      shape: 'data(shape)' as never,
      label: 'data(label)',
      'background-color': 'data(bgColor)',
      'border-color': 'data(borderColor)',
      'border-width': 'data(borderWidth)' as never,
      width: 'data(size)' as never,
      height: 'data(size)' as never,
      color: '#e6e9ef',
      'font-size': 11,
      'font-family': 'ui-sans-serif, system-ui, -apple-system, sans-serif',
      'text-valign': 'bottom',
      'text-margin-y': 5,
      'text-max-width': '120px',
      'text-wrap': 'ellipsis',
      'text-background-color': '#0b0d10',
      'text-background-opacity': 0.85,
      'text-background-padding': '2px',
    },
  },
  {
    selector: 'node[taint = "C"]',
    style: {
      'border-color': '#ef4444',
      'border-width': 3,
      'underlay-color': '#ef4444',
      'underlay-opacity': 0.22,
      'underlay-padding': 4,
    },
  },
  {
    selector: 'node[taint = "B"]',
    style: {
      'border-color': '#f5a524',
      'border-width': 2.5,
      'underlay-color': '#f5a524',
      'underlay-opacity': 0.16,
      'underlay-padding': 3,
    },
  },
  {
    selector: 'edge',
    style: {
      width: 1.5,
      'line-color': '#64748b',
      'target-arrow-color': '#64748b',
      'target-arrow-shape': 'triangle',
      'arrow-scale': 0.8,
      'curve-style': 'bezier',
      label: 'data(predicate)',
      'font-size': 9,
      color: '#7d8595',
      'text-rotation': 'autorotate',
      'text-background-color': '#0b0d10',
      'text-background-opacity': 0.85,
      'text-background-padding': '1px',
    },
  },
  {
    selector: 'edge[group = "ownership"]',
    style: {
      'line-style': 'solid',
      'line-color': '#94a3b8',
      'target-arrow-color': '#94a3b8',
    },
  },
  {
    selector: 'edge[group = "comm"]',
    style: {
      'line-style': 'dashed',
      'line-color': '#64748b',
      'target-arrow-color': '#64748b',
    },
  },
  {
    selector: 'edge[group = "tech"]',
    style: {
      'line-style': 'dotted',
      'line-color': '#0e9fbb',
      'target-arrow-color': '#0e9fbb',
    },
  },
  {
    selector: 'edge[group = "victim"]',
    style: {
      'line-style': 'solid',
      'line-color': '#ef4444',
      'target-arrow-color': '#ef4444',
    },
  },
  {
    selector: '.is-dimmed',
    style: {
      opacity: 0.2,
    },
  },
  {
    selector: 'node.is-selected',
    style: {
      'border-color': '#22d3ee',
      'border-width': 3,
      'underlay-color': '#22d3ee',
      'underlay-opacity': 0.25,
      'underlay-padding': 5,
    },
  },
  {
    selector: 'node.is-path',
    style: {
      'border-color': '#f5a524',
      'border-width': 3.5,
      'underlay-color': '#f5a524',
      'underlay-opacity': 0.28,
      'underlay-padding': 5,
      opacity: 1,
    },
  },
  {
    selector: 'edge.is-path',
    style: {
      width: 3.5,
      'line-color': '#f5a524',
      'target-arrow-color': '#f5a524',
      color: '#f5a524',
      opacity: 1,
    },
  },
];

export function GraphCanvas({
  nodes,
  edges,
  selectedNodeId,
  pathNodeIds = [],
  pathEdgeIds = [],
  layoutName = 'cose',
  onLayoutChange,
  onSelectNode,
  onShiftSelectNode,
  onExpandNode,
  onBoxSelect,
  expandingNodeId,
}: GraphCanvasProps) {
  const containerRef = React.useRef<HTMLDivElement | null>(null);
  const cyRef = React.useRef<Core | null>(null);

  // Keep latest callbacks in refs so Cytoscape listeners never go stale
  const callbacksRef = React.useRef({
    onSelectNode,
    onShiftSelectNode,
    onExpandNode,
    onBoxSelect,
  });
  callbacksRef.current = { onSelectNode, onShiftSelectNode, onExpandNode, onBoxSelect };

  const nodeById = React.useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes]);
  const nodeByIdRef = React.useRef(nodeById);
  nodeByIdRef.current = nodeById;

  const elements = React.useMemo<ElementDefinition[]>(() => {
    const degreeById = new Map<string, number>();
    for (const e of edges) {
      degreeById.set(e.source, (degreeById.get(e.source) ?? 0) + 1);
      degreeById.set(e.target, (degreeById.get(e.target) ?? 0) + 1);
    }

    const nodeEls: ElementDefinition[] = nodes.map((n) => {
      const typeKey = (n.type ?? 'other').toLowerCase();
      const riskKey = (n.risk ?? '').toLowerCase();
      const degree = n.degree ?? degreeById.get(n.id) ?? 0;
      const size = Math.min(52, Math.max(24, Math.round(22 + Math.sqrt(degree) * 6)));
      const label = n.canonical_name ?? n.value_norm ?? n.id;

      return {
        group: 'nodes',
        data: {
          id: n.id,
          label,
          type: typeKey,
          taint: (n.taint ?? 'A').toUpperCase(),
          risk: riskKey,
          shape: SHAPE_BY_TYPE[typeKey] ?? 'rectangle',
          bgColor: COLOR_BY_RISK[riskKey] ?? '#242a35',
          borderColor: '#475569',
          borderWidth: 1.5,
          size,
        },
      };
    });

    const nodeIds = new Set(nodes.map((n) => n.id));
    const edgeEls: ElementDefinition[] = edges
      .filter((e) => nodeIds.has(e.source) && nodeIds.has(e.target))
      .map((e) => ({
        group: 'edges',
        data: {
          id: e.id,
          source: e.source,
          target: e.target,
          predicate: e.predicate ?? '',
          group: predicateGroup(e.predicate),
        },
      }));

    return [...nodeEls, ...edgeEls];
  }, [nodes, edges]);

  // Initialize Cytoscape instance once
  React.useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const cy = cytoscape({
      container,
      style: CYTOSCAPE_STYLE,
      boxSelectionEnabled: true,
      wheelSensitivity: 0.2,
      minZoom: 0.1,
      maxZoom: 4,
    });
    cyRef.current = cy;

    cy.on('tap', 'node', (evt) => {
      const id = evt.target.id();
      const node = nodeByIdRef.current.get(id);
      if (!node) return;
      const originalEvent = evt.originalEvent as MouseEvent | undefined;
      if (originalEvent?.shiftKey && callbacksRef.current.onShiftSelectNode) {
        callbacksRef.current.onShiftSelectNode(node);
        return;
      }
      callbacksRef.current.onSelectNode?.(node);
    });

    cy.on('dbltap', 'node', (evt) => {
      const id = evt.target.id();
      const node = nodeByIdRef.current.get(id);
      if (node) {
        callbacksRef.current.onExpandNode?.(node);
      }
    });

    cy.on('tap', (evt) => {
      if (evt.target === cy) {
        callbacksRef.current.onSelectNode?.(null);
      }
    });

    cy.on('boxselect', () => {
      const selected = cy
        .nodes(':selected')
        .map((n) => nodeByIdRef.current.get(n.id()))
        .filter((n): n is GraphNode => Boolean(n));
      callbacksRef.current.onBoxSelect?.(selected);
    });

    return () => {
      cy.destroy();
      cyRef.current = null;
    };
  }, []);

  // Update elements & run layout when graph data or layoutName changes
  React.useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;

    cy.batch(() => {
      cy.elements().remove();
      if (elements.length > 0) {
        cy.add(elements);
      }
    });

    if (elements.length > 0) {
      const layout = cy.layout({
        name: layoutName,
        animate: false,
        fit: true,
        padding: 36,
        ...(layoutName === 'cose'
          ? {
              nodeRepulsion: () => 4500,
              idealEdgeLength: () => 90,
              numIter: nodes.length > 500 ? 250 : 600,
            }
          : {}),
      } as never);
      layout.run();
    }
  }, [elements, layoutName, nodes.length]);

  // Update selection & shortest-path highlight classes without re-running layout
  React.useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;

    const pathNodes = new Set(pathNodeIds);
    const pathEdges = new Set(pathEdgeIds);
    const hasPath = pathNodes.size > 0;

    cy.batch(() => {
      cy.elements().removeClass('is-selected is-path is-dimmed');

      if (hasPath) {
        cy.elements().addClass('is-dimmed');
        cy.nodes().forEach((n) => {
          if (pathNodes.has(n.id())) {
            n.removeClass('is-dimmed').addClass('is-path');
          }
        });
        cy.edges().forEach((e) => {
          if (
            pathEdges.has(e.id()) ||
            (pathNodes.has(e.source().id()) && pathNodes.has(e.target().id()) && pathEdges.size === 0)
          ) {
            e.removeClass('is-dimmed').addClass('is-path');
          }
        });
      }

      if (selectedNodeId) {
        const sel = cy.getElementById(selectedNodeId);
        if (sel.nonempty()) {
          sel.removeClass('is-dimmed').addClass('is-selected');
        }
      }
    });
  }, [selectedNodeId, pathNodeIds, pathEdgeIds, elements]);

  function handleZoom(factor: number) {
    const cy = cyRef.current;
    if (!cy) return;
    cy.zoom({
      level: cy.zoom() * factor,
      renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 },
    });
  }

  function handleFit() {
    cyRef.current?.fit(undefined, 36);
  }

  function handleExportPng() {
    const cy = cyRef.current;
    if (!cy) return;
    const blob = cy.png({ output: 'blob', bg: '#0b0d10', full: true, scale: 2 });
    triggerDownload(blob, 'meridian-graph.png');
  }

  function handleExportGexf() {
    const xml = serializeGraphToGexf(nodes, edges);
    triggerDownload(new Blob([xml], { type: 'application/gexf+xml;charset=utf-8' }), 'meridian-graph.gexf');
  }

  function handleExportCsv() {
    const csv = serializeGraphToCsv(nodes, edges);
    triggerDownload(new Blob([csv], { type: 'text/csv;charset=utf-8' }), 'meridian-edges.csv');
  }

  return (
    <div className="relative flex h-full min-h-[520px] w-full flex-col overflow-hidden rounded-md border border-line bg-canvas">
      {/* Canvas toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-surface px-3 py-2 text-xs">
        <div className="flex items-center gap-2">
          <label htmlFor="graph-layout" className="text-ink-4">
            Layout
          </label>
          <select
            id="graph-layout"
            value={layoutName}
            onChange={(e) => onLayoutChange?.(e.target.value as GraphLayoutName)}
            className="rounded border border-line bg-surface-2 px-2 py-1 text-xs text-ink-1 focus:border-cyan focus:outline-none"
          >
            <option value="cose">Force (cose)</option>
            <option value="concentric">Concentric</option>
            <option value="breadthfirst">Hierarchy</option>
            <option value="grid">Grid</option>
          </select>

          <div className="ml-1 flex items-center gap-1" role="group" aria-label="Zoom controls">
            <button
              type="button"
              onClick={() => handleZoom(1.25)}
              aria-label="Zoom in"
              className="rounded border border-line bg-surface-2 px-2 py-1 font-mono text-xs text-ink-2 hover:border-line-strong hover:text-ink-1"
            >
              +
            </button>
            <button
              type="button"
              onClick={() => handleZoom(0.8)}
              aria-label="Zoom out"
              className="rounded border border-line bg-surface-2 px-2 py-1 font-mono text-xs text-ink-2 hover:border-line-strong hover:text-ink-1"
            >
              −
            </button>
            <button
              type="button"
              onClick={handleFit}
              className="rounded border border-line bg-surface-2 px-2 py-1 text-xs text-ink-2 hover:border-line-strong hover:text-ink-1"
            >
              Fit
            </button>
          </div>
        </div>

        <div className="flex items-center gap-1.5" role="group" aria-label="Export graph">
          {expandingNodeId ? (
            <span className="mr-2 font-mono text-[11px] text-cyan">Expanding neighbors…</span>
          ) : null}
          <button
            type="button"
            onClick={handleExportPng}
            className="rounded border border-line bg-surface-2 px-2 py-1 text-xs text-ink-2 hover:border-cyan hover:text-cyan"
          >
            Export PNG
          </button>
          <button
            type="button"
            onClick={handleExportGexf}
            className="rounded border border-line bg-surface-2 px-2 py-1 text-xs text-ink-2 hover:border-cyan hover:text-cyan"
          >
            GEXF
          </button>
          <button
            type="button"
            onClick={handleExportCsv}
            className="rounded border border-line bg-surface-2 px-2 py-1 text-xs text-ink-2 hover:border-cyan hover:text-cyan"
          >
            CSV
          </button>
        </div>
      </div>

      {/* Cytoscape mount */}
      <div
        ref={containerRef}
        className="relative flex-1 bg-canvas"
        aria-label="Entity relationship link graph"
      />

      {/* Bottom legend & interaction guide */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line bg-surface px-3 py-1.5 text-[11px] text-ink-3">
        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-2.5 w-2.5 rounded-full border-2 border-taint-b bg-surface-2" />
            Taint B ring
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-2.5 w-2.5 rounded-full border-2 border-taint-c bg-surface-2" />
            Taint C ring
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block w-4 border-t border-ink-3" />
            Ownership
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block w-4 border-t border-dashed border-ink-4" />
            Association
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block w-4 border-t border-dotted border-cyan" />
            Infrastructure
          </span>
        </div>
        <span className="text-ink-4">
          Click: inspect · Shift+click: shortest path · Double-click: expand
        </span>
      </div>
    </div>
  );
}
