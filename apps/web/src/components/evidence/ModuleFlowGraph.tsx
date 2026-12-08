"use client";

import React, { useMemo, useState } from "react";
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

export function ModuleFlowGraph({
  nodes,
  edges,
}: {
  nodes: GraphNodeDTO[];
  edges: GraphEdgeDTO[];
}) {
  const [mobileMode, setMobileMode] = useState<"list" | "graph">("list");
  const [activeNodeId, setActiveNodeId] = useState<string | null>(null);

  const labelById = useMemo(() => {
    const map = new Map<string, string>();
    for (const n of nodes) map.set(n.id, `${n.label} (${n.type})`);
    return map;
  }, [nodes]);

  const connectedIds = useMemo(() => {
    if (!activeNodeId) return null;
    const set = new Set<string>([activeNodeId]);
    for (const e of edges) {
      if (e.source === activeNodeId) set.add(e.target);
      if (e.target === activeNodeId) set.add(e.source);
    }
    return set;
  }, [activeNodeId, edges]);

  const rfNodes = useMemo<Node[]>(() => {
    const cols = Math.max(1, Math.ceil(Math.sqrt(nodes.length)));
    return nodes.map((n, idx) => {
      const isSelected = activeNodeId === n.id;
      const isConnected = connectedIds ? connectedIds.has(n.id) : true;
      return {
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
          border: isSelected ? "1px solid var(--accent)" : "1px solid var(--border-strong)",
          background: isSelected ? "var(--accent-wash)" : "var(--surface)",
          color: "var(--text)",
          opacity: isConnected ? 1 : 0.45,
          fontSize: 13,
          padding: "8px 12px",
          width: 220,
          boxShadow: isSelected ? "0 0 0 2px var(--accent), var(--shadow-2)" : "var(--shadow-1)",
          transition: "opacity 120ms ease, background-color 120ms ease, box-shadow 120ms ease",
        },
      };
    });
  }, [nodes, activeNodeId, connectedIds]);

  const rfEdges = useMemo<Edge[]>(
    () =>
      edges.map((e) => {
        const linked = !activeNodeId || e.source === activeNodeId || e.target === activeNodeId;
        return {
          id: e.id,
          source: e.source,
          target: e.target,
          label: e.edge_type,
          style: {
            stroke: linked && activeNodeId ? "var(--accent)" : "var(--text-muted)",
            strokeWidth: linked && activeNodeId ? 2 : 1.25,
            opacity: linked ? 1 : 0.25,
          },
          labelStyle: { fontSize: 10, fill: "var(--text-secondary)" },
        };
      }),
    [edges, activeNodeId]
  );

  return (
    <div className="space-y-3">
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
          onNodeMouseEnter={(_, node) => setActiveNodeId(node.id)}
          onNodeMouseLeave={() => setActiveNodeId(null)}
          onNodeClick={(_, node) => setActiveNodeId((prev) => (prev === node.id ? null : node.id))}
          onPaneClick={() => setActiveNodeId(null)}
        >
          <Background />
          <Controls />
        </ReactFlow>
      </div>
    </div>
  );
}
