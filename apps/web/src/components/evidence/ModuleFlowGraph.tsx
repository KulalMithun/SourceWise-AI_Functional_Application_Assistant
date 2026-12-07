"use client";

import React, { useMemo } from "react";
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
        borderRadius: 6,
        border: "1px solid var(--border-strong)",
        background: "var(--surface)",
        color: "var(--text)",
        fontSize: 12,
        padding: "6px 10px",
        width: 210,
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
        style: { stroke: "var(--text-muted)" },
        labelStyle: { fontSize: 10, fill: "var(--text-secondary)" },
      })),
    [edges]
  );

  return (
    <div className="h-[480px] w-full rounded-panel border border-border bg-bg">
      <ReactFlow nodes={rfNodes} edges={rfEdges} fitView>
        <Background />
        <Controls />
      </ReactFlow>
    </div>
  );
}
