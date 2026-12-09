"use client";

import React, { useState } from "react";
import { useParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileText } from "lucide-react";
import { API_BASE_URL, ApiProblemError, apiRequest } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import { formatRelativeTime, shortSha } from "@/lib/utils";
import { AppShell } from "@/components/shell/AppShell";
import { Badge, StatusBadge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Panel, PanelHeader } from "@/components/ui/Card";
import { SelectMenu } from "@/components/ui/SelectMenu";
import { EmptyState, ErrorState, LoadingSkeleton } from "@/components/ui/StatePanels";

interface GeneratedDocItem {
  id: string;
  title: string;
  template: string;
  prompt: string;
  commit_sha: string;
  llm_provider?: string | null;
  llm_model?: string | null;
  status: string;
  error_message?: string | null;
  created_at: string;
}

const TEMPLATES = [
  { value: "functional_help_guide", label: "Functional Help Guide" },
  { value: "module_spec", label: "Module Specification" },
  { value: "role_permission_matrix", label: "Role & Permission Matrix" },
  { value: "business_rules_catalog", label: "Business Rules Catalog" },
  { value: "project_overview", label: "Project Overview" },
];

export default function ProjectDocumentsPage() {
  const params = useParams<{ id: string }>();
  const projectId = params.id;
  const { user } = useAuth();
  const queryClient = useQueryClient();

  const [template, setTemplate] = useState("functional_help_guide");
  const [prompt, setPrompt] = useState(
    "Generate a functional help guide for the User Management and Approval modules"
  );

  const docsQuery = useQuery({
    queryKey: ["project-docs", projectId],
    queryFn: () => apiRequest<GeneratedDocItem[]>(`/projects/${projectId}/documents`),
    refetchInterval: (query) =>
      (query.state.data || []).some((d) => ["queued", "generating"].includes(d.status))
        ? 1500
        : false,
  });

  const generateMutation = useMutation({
    mutationFn: () =>
      apiRequest<GeneratedDocItem>(`/projects/${projectId}/documents`, {
        method: "POST",
        body: JSON.stringify({ template, prompt: prompt.trim() }),
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["project-docs", projectId] });
    },
  });

  const canGenerate = user?.role !== "viewer";

  return (
    <AppShell projectId={projectId}>
      <div className="space-y-6">
        <div>
          <h1 className="text-[20px] font-semibold text-text">Documentation Export (DOCX & PDF)</h1>
          <p className="text-[13px] text-text-secondary">
            Generate structured functional documents with title page, table of contents, tables,
            diagrams, and evidence appendix.
          </p>
        </div>

        {canGenerate ? (
          <Panel className="p-4">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (prompt.trim().length >= 3) generateMutation.mutate();
              }}
              className="space-y-3"
            >
              <div className="grid gap-3 sm:grid-cols-3">
                <div className="space-y-1">
                  <label htmlFor="doc-template" className="block text-[14px] font-medium text-text">
                    Template
                  </label>
                  <SelectMenu
                    id="doc-template"
                    ariaLabel="Template"
                    value={template}
                    onChange={setTemplate}
                    options={TEMPLATES}
                  />
                </div>

                <div className="space-y-1 sm:col-span-2">
                  <label htmlFor="doc-prompt" className="block text-[13px] font-medium">
                    Scope or natural-language request
                  </label>
                  <input
                    id="doc-prompt"
                    type="text"
                    value={prompt}
                    onChange={(e) => setPrompt(e.target.value)}
                    className="h-9 w-full rounded-control border border-border bg-surface px-3 text-[13px]"
                  />
                </div>
              </div>

              {generateMutation.error ? (
                <div
                  role="alert"
                  className="rounded-control border border-danger/30 bg-danger-bg p-2.5 text-[13px] text-danger"
                >
                  {generateMutation.error instanceof ApiProblemError
                    ? generateMutation.error.detail
                    : "Generation failed."}
                </div>
              ) : null}

              <Button
                type="submit"
                variant="primary"
                disabled={generateMutation.isPending || prompt.trim().length < 3}
              >
                <FileText className="h-4 w-4" strokeWidth={1.5} />
                {generateMutation.isPending ? "Generating DOCX & PDF..." : "Generate Documentation"}
              </Button>
            </form>
          </Panel>
        ) : null}

        <Panel>
          <PanelHeader title="Generated Document History" />
          <div className="p-4">
            {docsQuery.isLoading ? (
              <LoadingSkeleton rows={3} />
            ) : docsQuery.error ? (
              <ErrorState
                detail={
                  docsQuery.error instanceof ApiProblemError
                    ? docsQuery.error.detail
                    : "Failed to load document history."
                }
                requestId={
                  docsQuery.error instanceof ApiProblemError ? docsQuery.error.requestId : null
                }
              />
            ) : (docsQuery.data || []).length === 0 ? (
              <EmptyState
                title="No documents generated yet"
                description="Choose a template above to build a downloadable DOCX and PDF package."
              />
            ) : (
              <div className="divide-y divide-border">
                {docsQuery.data?.map((doc) => (
                  <div
                    key={doc.id}
                    className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0"
                  >
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-[14px] font-semibold text-text">{doc.title}</span>
                        <StatusBadge status={doc.status} />
                        <Badge tone="neutral">commit {shortSha(doc.commit_sha)}</Badge>
                        {doc.llm_provider && doc.llm_model ? (
                          <Badge tone="neutral">
                            {doc.llm_provider} · {doc.llm_model}
                          </Badge>
                        ) : null}
                      </div>
                      <p className="mt-0.5 text-[12px] text-text-secondary">
                        {doc.prompt} · {formatRelativeTime(doc.created_at)}
                      </p>
                      {doc.error_message ? (
                        <p className="mt-1 text-[12px] text-danger">{doc.error_message}</p>
                      ) : null}
                    </div>

                    {doc.status === "completed" ? (
                      <div className="flex items-center gap-2">
                        <a
                          href={`${API_BASE_URL}/projects/${projectId}/documents/${doc.id}/download?format=docx`}
                          className="inline-flex h-8 items-center gap-1.5 rounded-control border border-border bg-surface px-3 text-[12px] font-medium text-text hover:bg-surface-subtle"
                        >
                          <Download className="h-3.5 w-3.5" strokeWidth={1.5} />
                          DOCX
                        </a>
                        <a
                          href={`${API_BASE_URL}/projects/${projectId}/documents/${doc.id}/download?format=pdf`}
                          className="inline-flex h-8 items-center gap-1.5 rounded-control border border-border bg-surface px-3 text-[12px] font-medium text-text hover:bg-surface-subtle"
                        >
                          <Download className="h-3.5 w-3.5" strokeWidth={1.5} />
                          PDF
                        </a>
                      </div>
                    ) : doc.status === "queued" || doc.status === "generating" ? (
                      <div className="flex items-center gap-2 text-[12px] text-text-secondary">
                        <span className="inline-block h-2 w-2 rounded-full bg-accent motion-safe:animate-pulse" />
                        <span>
                          {doc.status === "queued"
                            ? "Queued for export..."
                            : "Rendering DOCX and PDF..."}
                        </span>
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </div>
        </Panel>
      </div>
    </AppShell>
  );
}
