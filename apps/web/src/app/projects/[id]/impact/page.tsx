"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMutation } from "@tanstack/react-query";
import { GitBranch } from "lucide-react";
import { ApiProblemError, apiRequest } from "@/lib/api-client";
import { AppShell } from "@/components/shell/AppShell";
import { ProviderNotConfiguredNotice } from "@/components/shell/WorkspaceNotices";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Panel, PanelHeader } from "@/components/ui/Card";
import { ErrorState, LoadingSkeleton } from "@/components/ui/StatePanels";
import { MermaidDiagram } from "@/components/evidence/MermaidDiagram";

interface ImpactResponse {
  proposed_change: string;
  analyzed_commit_sha: string | null;
  llm_provider?: string | null;
  llm_model?: string | null;
  current_behavior: string;
  how_currently_implemented: string;
  modules_involved: string[];
  frontend_impact: string;
  backend_api_impact: string;
  database_impact: string;
  permission_role_impact: string;
  notifications_integrations_impact: string;
  downstream_effects: string;
  areas_for_developer_validation: string[];
  indicative_complexity: "Low" | "Medium" | "High";
  complexity_score: number;
  complexity_explanation: string;
  mermaid_diagram?: string | null;
  complexity_signals: {
    files_touched: number;
    layers_crossed: string[];
    schema_changes: boolean;
    dependent_count: number;
    has_tests_for_area: boolean;
  };
  evidence: Array<{
    file_path: string;
    line_start: number;
    line_end: number;
  }>;
}

export default function ProjectImpactPage() {
  const params = useParams<{ id: string }>();
  const projectId = params.id;
  const [proposedChange, setProposedChange] = useState("");
  const [result, setResult] = useState<ImpactResponse | null>(null);

  const analyzeMutation = useMutation({
    mutationFn: (text: string) =>
      apiRequest<ImpactResponse>(`/projects/${projectId}/impact-analysis`, {
        method: "POST",
        body: JSON.stringify({ proposed_change: text }),
      }),
    onSuccess: (data) => setResult(data),
  });

  function complexityTone(label: string) {
    if (label === "Low") return "success";
    if (label === "High") return "danger";
    return "warning";
  }

  return (
    <AppShell projectId={projectId}>
      <div className="space-y-6">
        <div>
          <h1 className="text-[20px] font-semibold text-text">Enhancement Impact Analysis</h1>
          <p className="text-[13px] text-text-secondary">
            Evaluate a proposed client change across frontend, backend, data model, roles, and
            downstream dependencies.
          </p>
        </div>

        <ProviderNotConfiguredNotice />

        <Panel className="p-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (proposedChange.trim().length >= 5) {
                analyzeMutation.mutate(proposedChange.trim());
              }
            }}
            className="space-y-3"
          >
            <label htmlFor="impact-input" className="block text-[13px] font-medium text-text">
              Proposed enhancement in plain language
            </label>
            <textarea
              id="impact-input"
              rows={3}
              value={proposedChange}
              onChange={(e) => setProposedChange(e.target.value)}
              placeholder="Example: Can we allow a purchase order to have multiple approval levels instead of one?"
              className="w-full rounded-control border border-border bg-surface p-3 text-[14px] text-text placeholder:text-text-muted"
            />
            <div className="flex items-center gap-2">
              <Button
                type="submit"
                variant="primary"
                disabled={analyzeMutation.isPending || proposedChange.trim().length < 5}
              >
                <GitBranch className="h-4 w-4" strokeWidth={1.5} />
                {analyzeMutation.isPending ? "Analyzing graph signals..." : "Analyze Impact"}
              </Button>
            </div>
          </form>
        </Panel>

        {analyzeMutation.isPending ? (
          <LoadingSkeleton rows={4} />
        ) : analyzeMutation.error ? (
          <ErrorState
            detail={
              analyzeMutation.error instanceof ApiProblemError
                ? analyzeMutation.error.detail
                : "Impact analysis failed."
            }
            requestId={
              analyzeMutation.error instanceof ApiProblemError
                ? analyzeMutation.error.requestId
                : null
            }
          />
        ) : result ? (
          <div className="space-y-4">
            <Panel className="p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="text-[12px] font-medium text-text-muted">
                    Indicative Complexity (Graph-Computed)
                  </p>
                  <div className="mt-1 flex items-center gap-2">
                    <Badge tone={complexityTone(result.indicative_complexity)}>
                      Indicative Complexity: {result.indicative_complexity} (
                      {result.complexity_score}/100)
                    </Badge>
                    {result.analyzed_commit_sha ? (
                      <Badge tone="neutral">commit {result.analyzed_commit_sha.slice(0, 7)}</Badge>
                    ) : null}
                    {result.llm_provider && result.llm_model ? (
                      <Badge tone="neutral">
                        {result.llm_provider} · {result.llm_model}
                      </Badge>
                    ) : null}
                  </div>
                </div>
                <div className="flex flex-wrap gap-2 text-[12px] text-text-secondary tabular-nums">
                  <span>Files: {result.complexity_signals.files_touched}</span>
                  <span>Layers: {result.complexity_signals.layers_crossed.join(", ")}</span>
                  <span>
                    Schema impact: {result.complexity_signals.schema_changes ? "Yes" : "No"}
                  </span>
                  <span>Dependents: {result.complexity_signals.dependent_count}</span>
                </div>
              </div>
              <p className="mt-2 text-[13px] text-text-secondary">
                {result.complexity_explanation}
              </p>
            </Panel>

            {result.mermaid_diagram ? (
              <Panel>
                <PanelHeader
                  title="Impact Flow Diagram"
                  description="Traced dependency flow across affected modules, architectural layers, and downstream callers."
                />
                <div className="p-4">
                  <MermaidDiagram chart={result.mermaid_diagram} />
                </div>
              </Panel>
            ) : null}

            <div className="grid gap-4 md:grid-cols-2">
              {[
                { title: "Current Behavior", body: result.current_behavior },
                { title: "How Currently Implemented", body: result.how_currently_implemented },
                { title: "Frontend Impact", body: result.frontend_impact },
                { title: "Backend / API Impact", body: result.backend_api_impact },
                { title: "Database / Data-Model Impact", body: result.database_impact },
                { title: "Permission / Role Impact", body: result.permission_role_impact },
                {
                  title: "Notifications & Integrations Affected",
                  body: result.notifications_integrations_impact,
                },
                { title: "Downstream Effects", body: result.downstream_effects },
              ].map((sec) => (
                <Panel key={sec.title} className="p-4">
                  <h2 className="text-[14px] font-semibold text-text">{sec.title}</h2>
                  <p className="mt-1 text-[13px] text-text-secondary">{sec.body}</p>
                </Panel>
              ))}
            </div>

            <Panel>
              <PanelHeader title="Modules Involved & Developer Validation" />
              <div className="grid gap-4 p-4 md:grid-cols-2">
                <div>
                  <h3 className="text-[13px] font-semibold text-text">Modules / Components</h3>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {result.modules_involved.map((m) => (
                      <Badge key={m} tone="accent">
                        {m}
                      </Badge>
                    ))}
                  </div>
                  <h3 className="mt-4 text-[13px] font-semibold text-text">Inspected Evidence</h3>
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {result.evidence.map((ev, i) => (
                      <Link
                        key={i}
                        href={`/projects/${projectId}/qa?file=${encodeURIComponent(ev.file_path)}&line=${ev.line_start}`}
                        className="rounded-control border border-border bg-surface-subtle px-2 py-0.5 font-mono text-[11px] text-accent hover:underline"
                      >
                        {ev.file_path}:L{ev.line_start}
                      </Link>
                    ))}
                  </div>
                </div>
                <div>
                  <h3 className="text-[13px] font-semibold text-text">
                    Areas Requiring Developer Validation
                  </h3>
                  <ul className="mt-1.5 list-disc space-y-1 pl-5 text-[13px] text-text-secondary">
                    {result.areas_for_developer_validation.map((v, i) => (
                      <li key={i}>{v}</li>
                    ))}
                  </ul>
                </div>
              </div>
            </Panel>
          </div>
        ) : null}
      </div>
    </AppShell>
  );
}
