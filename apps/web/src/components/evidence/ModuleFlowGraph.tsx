"use client";

import React, { useId, useMemo, useState } from "react";
import { Background, Controls, type Edge, type Node, ReactFlow } from "@xyflow/react";
import "@xyflow/react/dist/style.css";

export interface GraphNodeDTO {
  id: string;
  type: string;
  label: string;
}

export interface GraphEdgeDTO {
  id: string;
  source: string;
  target: string;
  edge_type: string;
  confidence: number;
}

function escapeAttr(val: string): string {
  return val.replace(/\\/g, "\\\\").replace(/"/g, '\\"');
}

export function ModuleFlowGraph({
  nodes,
  edges,
}: {
  nodes: GraphNodeDTO[];
  edges: GraphEdgeDTO[];
}) {
  const scopeId = useId().replace(/:/g, "");
  const scopeClass = `sw-flow-${scopeId}`;
  const [mobileMode, setMobileMode] = useState<"list" | "graph">("list");
  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);

  const activeNodeId = hoveredNodeId || selectedNodeId;

  const labelById = useMemo(() => {
    const map = new Map<string, string>();
    for (const n of nodes) map.set(n.id, `${n.label} (${n.type})`);
    return map;
  }, [nodes]);

  const rfNodes = useMemo<Node[]>(() => {
    const cols = Math.max(1, Math.ceil(Math.sqrt(nodes.length)));
    return nodes.map((n, idx) => ({
      id: n.id,
      position: {
        x: (idx % cols) * 240,
        y: Math.floor(idx / cols) * 110,
      },
      data: {
        label: `${n.label} (${n.type})`,
      },
      style: {
        boxSizing: "border-box" as const,
        borderRadius: 10,
        border: "1px solid var(--border-strong)",
        background: "var(--surface)",
        color: "var(--text)",
        fontSize: 13,
        padding: "8px 12px",
        width: 220,
        boxShadow: "var(--shadow-1)",
      },
    }));
  }, [nodes]);

  const rfEdges = useMemo<Edge[]>(
    () =>
      edges.map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        label: e.edge_type,
        style: {
          stroke: "var(--text-muted)",
          strokeWidth: 1.25,
        },
        labelStyle: { fontSize: 10, fill: "var(--text-secondary)" },
      })),
    [edges]
  );

  // Highlight active and connected nodes purely via scoped CSS so React Flow never re-mounts DOM nodes on hover.
  const highlightCss = useMemo(() => {
    if (!activeNodeId) return "";
    const connectedNodes = new Set<string>([activeNodeId]);
    const connectedEdges = new Set<string>();
    for (const e of edges) {
      if (e.source === activeNodeId) {
        connectedNodes.add(e.target);
        connectedEdges.add(e.id);
      }
      if (e.target === activeNodeId) {
        connectedNodes.add(e.source);
        connectedEdges.add(e.id);
      }
    }

    const nodeRules = Array.from(connectedNodes)
      .map((id) => `.${scopeClass} .react-flow__node[data-id="${escapeAttr(id)}"] { opacity: 1; }`)
      .join("\n");

    const edgeRules = Array.from(connectedEdges)
      .map(
        (id) =>
          `.${scopeClass} .react-flow__edge[data-id="${escapeAttr(id)}"] { opacity: 1; }
.${scopeClass} .react-flow__edge[data-id="${escapeAttr(id)}"] .react-flow__edge-path { stroke: var(--accent); stroke-width: 2px; }`
      )
      .join("\n");

    const activeSel = `.${scopeClass} .react-flow__node[data-id="${escapeAttr(activeNodeId)}"]`;
    return `
.${scopeClass} .react-flow__node { opacity: 0.42; transition: opacity 120ms ease; }
.${scopeClass} .react-flow__edge { opacity: 0.25; transition: opacity 120ms ease; }
${nodeRules}
${edgeRules}
${activeSel} {
  opacity: 1 !important;
  border-color: var(--accent) !important;
  background: var(--accent-wash) !important;
  box-shadow: 0 0 0 2px var(--accent), var(--shadow-2) !important;
}`;
  }, [activeNodeId, edges, scopeClass]);

  return (
    <div className={`space-y-3 ${scopeClass}`}>
      {highlightCss ? <style>{highlightCss}</style> : null}

      <div className="flex items-center justify-between gap-2 md:hidden">
        <span className="text-[12px] font-medium text-text-secondary">
          {nodes.length} nodes, {edges.length} edges
        </span>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setMobileMode("list")}
            aria-pressed={mobileMode === "list"}
            className={`min-h-[44px] rounded-control border px-3 text-[13px] font-medium ${
              mobileMode === "list"
                ? "border-accent bg-accent-tint text-accent"
                : "border-border bg-surface text-text-secondary"
            }`}
          >
            List
          </button>
          <button
            type="button"
            onClick={() => setMobileMode("graph")}
            aria-pressed={mobileMode === "graph"}
            className={`min-h-[44px] rounded-control border px-3 text-[13px] font-medium ${
              mobileMode === "graph"
                ? "border-accent bg-accent-tint text-accent"
                : "border-border bg-surface text-text-secondary"
            }`}
          >
            Interactive Graph
          </button>
        </div>
      </div>

      {mobileMode === "list" ? (
        <ul className="divide-y divide-border rounded-panel border border-border bg-surface md:hidden">
          {edges.map((e) => (
            <li key={e.id} className="space-y-1 p-3 text-[13px]">
              <p className="font-medium text-text">{labelById.get(e.source) || e.source}</p>
              <p className="font-mono text-[11px] text-accent">{e.edge_type}</p>
              <p className="text-text-secondary">{labelById.get(e.target) || e.target}</p>
            </li>
          ))}
        </ul>
      ) : null}

      <div
        className={`h-[400px] md:h-[480px] w-full touch-none rounded-panel border border-border bg-bg ${
          mobileMode === "list" ? "hidden md:block" : "block"
        }`}
      >
        <ReactFlow
          nodes={rfNodes}
          edges={rfEdges}
          fitView
          minZoom={0.25}
          nodesConnectable={false}
          panOnDrag
          zoomOnPinch
          zoomOnScroll
          onNodeMouseEnter={(_, node) => setHoveredNodeId(node.id)}
          onNodeMouseLeave={() => setHoveredNodeId(null)}
          onNodeClick={(_, node) =>
            setSelectedNodeId((prev) => (prev === node.id ? null : node.id))
          }
          onPaneClick={() => {
            setHoveredNodeId(null);
            setSelectedNodeId(null);
          }}
        >
          <Background />
          <Controls />
        </ReactFlow>
      </div>
    </div>
  );
}
