"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ApiProblemError, apiRequest } from "@/lib/api-client";
import { AppShell } from "@/components/shell/AppShell";
import {
  type GraphEdgeDTO,
  type GraphNodeDTO,
  ModuleFlowGraph,
} from "@/components/evidence/ModuleFlowGraph";
import { Badge, ConfidenceBadge } from "@/components/ui/Badge";
import { Panel } from "@/components/ui/Card";
import { DataTable } from "@/components/ui/DataTable";
import { EmptyState, ErrorState, LoadingSkeleton } from "@/components/ui/StatePanels";

interface KnowledgeEvidenceDTO {
  file_path: string;
  symbol_name?: string | null;
  line_start: number;
  line_end: number;
  snippet: string;
}

interface KnowledgeItemDTO {
  id: string;
  item_type: string;
  title: string;
  module_name: string;
  summary: string;
  confidence: string;
  is_fallback: boolean;
  evidence: KnowledgeEvidenceDTO[];
}

const TABS = [
  { key: "all", label: "All Items" },
  { key: "Module", label: "Modules" },
  { key: "Workflow", label: "Workflows" },
  { key: "BusinessRule", label: "Business Rules" },
  { key: "Role", label: "Roles & Permissions" },
  { key: "Entity", label: "Entities" },
  { key: "Integration", label: "Integrations" },
  { key: "ErrorScenario", label: "Error Scenarios" },
  { key: "graph", label: "Module Dependency Graph" },
];

export default function ProjectKnowledgePage() {
  const params = useParams<{ id: string }>();
  const projectId = params.id;
  const [activeTab, setActiveTab] = useState("all");
  const [moduleFilter, setModuleFilter] = useState("");

  const knowledgeQuery = useQuery({
    queryKey: ["knowledge", projectId, activeTab, moduleFilter],
    queryFn: () => {
      const qs = new URLSearchParams({ limit: "200" });
      if (activeTab !== "all" && activeTab !== "graph") qs.set("item_type", activeTab);
      if (moduleFilter) qs.set("module", moduleFilter);
      return apiRequest<{ items: KnowledgeItemDTO[] }>(
        `/projects/${projectId}/knowledge?${qs.toString()}`
      );
    },
    enabled: activeTab !== "graph",
  });

  const graphQuery = useQuery({
    queryKey: ["graph", projectId],
    queryFn: () =>
      apiRequest<{ nodes: GraphNodeDTO[]; edges: GraphEdgeDTO[]; modules: string[] }>(
        `/projects/${projectId}/graph?level=all`
      ),
  });

  const modulesList = useMemo(() => graphQuery.data?.modules || [], [graphQuery.data]);

  return (
    <AppShell projectId={projectId}>
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-[20px] font-semibold text-text">Knowledge Explorer</h1>
            <p className="text-[13px] text-text-secondary">
              Browse extracted modules, business rules, role permissions, entities, integrations,
              and dependencies.
            </p>
          </div>
          <label className="flex items-center gap-2 text-[13px]">
            <span className="text-text-secondary">Module:</span>
            <select
              aria-label="Filter by module"
              value={moduleFilter}
              onChange={(e) => setModuleFilter(e.target.value)}
              className="h-8 rounded-control border border-border bg-surface px-2.5 text-[13px]"
            >
              <option value="">All modules</option>
              {modulesList.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="flex flex-wrap gap-1.5 border-b border-border pb-2" role="tablist">
          {TABS.map((t) => (
            <button
              key={t.key}
              type="button"
              role="tab"
              aria-selected={activeTab === t.key}
              onClick={() => setActiveTab(t.key)}
              className={`rounded-control px-3 py-1.5 text-[13px] font-medium ${
                activeTab === t.key
                  ? "bg-accent-tint text-accent"
                  : "text-text-secondary hover:bg-surface-subtle hover:text-text"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        {activeTab === "graph" ? (
          graphQuery.isLoading ? (
            <LoadingSkeleton rows={4} />
          ) : graphQuery.error ? (
            <ErrorState
              detail={
                graphQuery.error instanceof ApiProblemError
                  ? graphQuery.error.detail
                  : "Unable to load dependency graph."
              }
              requestId={
                graphQuery.error instanceof ApiProblemError ? graphQuery.error.requestId : null
              }
            />
          ) : (graphQuery.data?.nodes || []).length === 0 ? (
            <EmptyState
              title="No dependency edges indexed"
              description="Run repository ingestion to compute the code and module dependency graph."
            />
          ) : (
            <Panel className="p-3">
              <ModuleFlowGraph
                nodes={graphQuery.data?.nodes || []}
                edges={graphQuery.data?.edges || []}
              />
            </Panel>
          )
        ) : knowledgeQuery.isLoading ? (
          <LoadingSkeleton rows={4} />
        ) : knowledgeQuery.error ? (
          <ErrorState
            detail={
              knowledgeQuery.error instanceof ApiProblemError
                ? knowledgeQuery.error.detail
                : "Unable to load knowledge items."
            }
            requestId={
              knowledgeQuery.error instanceof ApiProblemError
                ? knowledgeQuery.error.requestId
                : null
            }
          />
        ) : (knowledgeQuery.data?.items || []).length === 0 ? (
          <EmptyState
            title="No knowledge items match this filter"
            description="Try switching tabs, clearing the module filter, or re-running ingestion."
          />
        ) : (
          <DataTable
            rows={knowledgeQuery.data?.items || []}
            rowKey={(r) => r.id}
            searchPlaceholder="Search rules, roles, entities..."
            searchFilter={(row, q) =>
              `${row.title} ${row.summary} ${row.module_name} ${row.item_type}`
                .toLowerCase()
                .includes(q)
            }
            columns={[
              {
                key: "type",
                header: "Category",
                sortValue: (r) => r.item_type,
                render: (r) => <Badge tone="neutral">{r.item_type}</Badge>,
              },
              {
                key: "module",
                header: "Module",
                sortValue: (r) => r.module_name,
                render: (r) => <span className="font-mono text-[12px]">{r.module_name}</span>,
              },
              {
                key: "title",
                header: "Item & Functional Behavior",
                sortValue: (r) => r.title,
                render: (r) => (
                  <div>
                    <p className="font-semibold text-text">{r.title}</p>
                    <p className="mt-0.5 text-[12px] text-text-secondary">{r.summary}</p>
                  </div>
                ),
              },
              {
                key: "confidence",
                header: "Confidence",
                sortValue: (r) => r.confidence,
                render: (r) => (
                  <div className="space-y-1">
                    <ConfidenceBadge confidence={r.confidence} />
                    {r.is_fallback ? <Badge tone="warning">Fallback parser</Badge> : null}
                  </div>
                ),
              },
              {
                key: "evidence",
                header: "Evidence",
                render: (r) => (
                  <div className="flex flex-wrap gap-1">
                    {r.evidence.map((ev, i) => (
                      <Link
                        key={i}
                        href={`/projects/${projectId}/qa?file=${encodeURIComponent(ev.file_path)}&line=${ev.line_start}`}
                        className="rounded-control border border-border bg-surface-subtle px-2 py-0.5 font-mono text-[11px] text-accent hover:underline"
                      >
                        {ev.file_path}:L{ev.line_start}
                      </Link>
                    ))}
                  </div>
                ),
              },
            ]}
          />
        )}
      </div>
    </AppShell>
  );
}
