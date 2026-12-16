"use client";

import React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  FileText,
  GitBranch,
  Layers,
  ListChecks,
  MessageSquare,
  Plug,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Users,
  Workflow,
  XCircle,
} from "lucide-react";
import { ApiProblemError, apiRequest, type ProjectItem } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import { formatMiddleTruncate, shortSha } from "@/lib/utils";
import { AppShell } from "@/components/shell/AppShell";
import {
  ProviderNotConfiguredNotice,
  ReindexRequiredBanner,
} from "@/components/shell/WorkspaceNotices";
import { Badge, StatusBadge } from "@/components/ui/Badge";
import { Panel, PanelHeader } from "@/components/ui/Card";
import { CountUpNumber } from "@/components/ui/CountUpNumber";
import {
  EmptyState,
  ErrorState,
  LoadingSkeleton,
  NoPermissionState,
  PartialFailureBanner,
} from "@/components/ui/StatePanels";

interface EvidenceRef {
  file_path: string;
  symbol_name?: string | null;
  line_start: number;
  line_end: number;
  snippet?: string;
}

interface CitedStatement {
  text: string;
  evidence: EvidenceRef[];
}

interface PlainLanguageRole {
  name: string;
  can_do: CitedStatement[];
  cannot_do: CitedStatement[];
}

interface PlainLanguageSummary {
  overview: CitedStatement[];
  roles: PlainLanguageRole[];
  capabilities: CitedStatement[];
  main_process: CitedStatement[];
  key_rules: CitedStatement[];
  unconfirmed: string[];
}

interface BriefResponse {
  project_id: string;
  project_name: string;
  status: string;
  analyzed_commit_sha: string | null;
  analyzed_at: string | null;
  brief: {
    purpose?: string;
    major_capabilities?: string[];
    key_workflows?: string[];
    plain_summary?: PlainLanguageSummary;
    technical_snapshot?: {
      languages?: string[];
      frameworks?: string[];
      file_count?: number;
      commit_sha?: string;
      has_fallback_files?: boolean;
    };
  };
  modules: Array<{ title: string; summary: string; evidence: EvidenceRef[] }>;
  workflows?: Array<{ title: string; summary: string; module: string; evidence: EvidenceRef[] }>;
  roles: Array<{ title: string; summary: string; module: string; evidence: EvidenceRef[] }>;
  rules: Array<{ title: string; summary: string; module: string; evidence: EvidenceRef[] }>;
  entities: Array<{ title: string; summary: string; module: string; evidence: EvidenceRef[] }>;
  integrations: Array<{ title: string; summary: string; module: string; evidence: EvidenceRef[] }>;
  dependencies?: Array<{
    source: string;
    target: string;
    relationship: string;
    evidence: EvidenceRef[];
  }>;
}

function EvidenceChips({ projectId, items }: { projectId: string; items: EvidenceRef[] }) {
  if (!items.length) return null;
  return (
    <div className="mt-2 flex flex-wrap gap-1.5">
      {items.slice(0, 3).map((ev, idx) => {
        const fullLabel = `${ev.file_path}:L${ev.line_start}`;
        const shortLabel = `${formatMiddleTruncate(ev.file_path, 24)}:L${ev.line_start}`;
        return (
          <Link
            key={`${ev.file_path}-${idx}`}
            href={`/projects/${projectId}/qa?file=${encodeURIComponent(ev.file_path)}&line=${ev.line_start}`}
            title={fullLabel}
            className="inline-flex max-w-full items-center rounded-control border border-border bg-surface px-2 py-0.5 font-mono text-[11px] text-accent hover:underline"
          >
            <span className="truncate">{shortLabel}</span>
          </Link>
        );
      })}
    </div>
  );
}

export default function ProjectBriefPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const queryClient = useQueryClient();
  const { user } = useAuth();
  const projectId = params.id;
  const canModify = user?.role !== "viewer";

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["project-brief", projectId],
    queryFn: () => apiRequest<BriefResponse>(`/projects/${projectId}/brief`),
    enabled: Boolean(projectId),
  });

  const projectQuery = useQuery({
    queryKey: ["project-detail-notice", projectId],
    queryFn: () => apiRequest<ProjectItem>(`/projects/${projectId}`),
    enabled: Boolean(projectId),
  });

  const resyncMutation = useMutation({
    mutationFn: () =>
      apiRequest<{ id: string }>(`/projects/${projectId}/resync`, { method: "POST" }),
    onSuccess: (run) => {
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      void queryClient.invalidateQueries({ queryKey: ["project-detail-notice", projectId] });
      router.push(`/projects/${projectId}/ingestion?run=${run.id}&redirect=brief`);
    },
  });

  const regenerateSummaryMutation = useMutation({
    mutationFn: () =>
      apiRequest<BriefResponse>(`/projects/${projectId}/brief/regenerate`, { method: "POST" }),
    onSuccess: (updated) => {
      queryClient.setQueryData(["project-brief", projectId], updated);
    },
  });

  const plainSummary = data?.brief.plain_summary;

  return (
    <AppShell projectId={projectId}>
      {isLoading ? (
        <LoadingSkeleton rows={5} />
      ) : error instanceof ApiProblemError && error.status === 403 ? (
        <NoPermissionState />
      ) : error ? (
        <ErrorState
          detail={error instanceof ApiProblemError ? error.detail : "Failed to load project brief."}
          requestId={error instanceof ApiProblemError ? error.requestId : null}
          onRetry={() => void refetch()}
        />
      ) : !data ? (
        <EmptyState
          title="Project brief unavailable"
          description="Run ingestion to generate the brief."
        />
      ) : (
        <div className="space-y-6">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2.5">
                <h1 className="text-[24px] font-semibold leading-8 text-text">
                  {data.project_name}
                </h1>
                <StatusBadge status={data.status} />
                <Badge tone="neutral">commit {shortSha(data.analyzed_commit_sha)}</Badge>
              </div>
              {!plainSummary ? (
                <p className="prose-measure mt-1 text-[14px] text-text-secondary">
                  {data.brief.purpose ||
                    "Analyze the repository to populate the functional overview."}
                </p>
              ) : null}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Link
                href={`/projects/${projectId}/qa`}
                className="inline-flex min-h-[44px] lg:min-h-[40px] [@media(pointer:coarse)]:min-h-[44px] items-center gap-2 rounded-control bg-accent-solid px-4 text-[13px] font-medium text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.22),var(--shadow-1)] transition-colors duration-[var(--motion-fast)] hover:bg-accent-solid-hover"
              >
                <MessageSquare className="h-[18px] w-[18px]" strokeWidth={1.75} />
                Ask Q&A
              </Link>
              {canModify ? (
                <button
                  type="button"
                  disabled={resyncMutation.isPending}
                  onClick={() => resyncMutation.mutate()}
                  className="inline-flex min-h-[44px] lg:min-h-[40px] [@media(pointer:coarse)]:min-h-[44px] items-center gap-2 rounded-control border border-border bg-surface px-4 text-[13px] font-medium text-text shadow-elev-1 transition-colors duration-[var(--motion-fast)] hover:bg-surface-subtle disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <RefreshCw
                    className={`h-[18px] w-[18px] ${resyncMutation.isPending ? "animate-spin" : ""}`}
                    strokeWidth={1.75}
                  />
                  {resyncMutation.isPending ? "Re-syncing..." : "Re-sync"}
                </button>
              ) : null}
              <Link
                href={`/projects/${projectId}/impact`}
                className="inline-flex min-h-[44px] lg:min-h-[40px] [@media(pointer:coarse)]:min-h-[44px] items-center gap-2 rounded-control border border-border bg-surface px-4 text-[13px] font-medium text-text shadow-elev-1 transition-colors duration-[var(--motion-fast)] hover:bg-surface-subtle"
              >
                <GitBranch className="h-[18px] w-[18px]" strokeWidth={1.75} />
                Impact Analysis
              </Link>
              <Link
                href={`/projects/${projectId}/documents`}
                className="inline-flex min-h-[44px] lg:min-h-[40px] [@media(pointer:coarse)]:min-h-[44px] items-center gap-2 rounded-control border border-border bg-surface px-4 text-[13px] font-medium text-text shadow-elev-1 transition-colors duration-[var(--motion-fast)] hover:bg-surface-subtle"
              >
                <FileText className="h-[18px] w-[18px]" strokeWidth={1.75} />
                Export Docs
              </Link>
            </div>
          </div>

          {data.status !== "ready" ? (
            <EmptyState
              title="Repository ingestion has not completed"
              description="Open the ingestion status view to watch progress or start analysis."
            />
          ) : (
            <>
              <ProviderNotConfiguredNotice />
              <ReindexRequiredBanner project={projectQuery.data} />
              {regenerateSummaryMutation.isError ? (
                <PartialFailureBanner
                  title="Could not regenerate summary"
                  detail={
                    regenerateSummaryMutation.error instanceof ApiProblemError
                      ? regenerateSummaryMutation.error.detail
                      : "Failed to regenerate plain-language summary. Please try again."
                  }
                />
              ) : null}
              {/* 1. Plain-language summary at the top */}
              {plainSummary ? (
                <section aria-label="Plain language summary" className="space-y-4">
                  <Panel className="border-accent/25 bg-accent-tint shadow-elev-2">
                    <PanelHeader
                      title="Functional Brief Overview"
                      description="Verified overview of what this application does."
                      actions={
                        <>
                          <Badge tone="accent">Executive Brief</Badge>
                          {canModify ? (
                            <button
                              type="button"
                              disabled={regenerateSummaryMutation.isPending}
                              onClick={() => regenerateSummaryMutation.mutate()}
                              title="Regenerate plain-language summary"
                              aria-label="Regenerate summary"
                              className="inline-flex h-7 items-center gap-1.5 rounded-control border border-border bg-surface px-2.5 text-[12px] font-medium text-text-secondary shadow-elev-1 transition-colors duration-[var(--motion-fast)] hover:bg-surface-subtle hover:text-text disabled:cursor-not-allowed disabled:opacity-50"
                            >
                              <RefreshCw
                                className={`h-3.5 w-3.5 ${regenerateSummaryMutation.isPending ? "animate-spin" : ""}`}
                                strokeWidth={1.75}
                              />
                              {regenerateSummaryMutation.isPending
                                ? "Regenerating..."
                                : "Regenerate"}
                            </button>
                          ) : null}
                        </>
                      }
                    />
                    <div className="divide-y divide-border/70">
                      {plainSummary.overview.map((stmt, idx) => (
                        <div key={idx} className="px-5 py-4">
                          <p className="w-full text-[16px] leading-[1.7] text-text sm:text-[16.5px]">
                            {stmt.text}
                          </p>
                          <EvidenceChips projectId={projectId} items={stmt.evidence} />
                        </div>
                      ))}
                    </div>
                  </Panel>

                  <div className="grid gap-4 lg:grid-cols-2">
                    <Panel>
                      <PanelHeader
                        title="Main process"
                        description="Step-by-step flow from start to finish."
                      />
                      <ol className="divide-y divide-border">
                        {plainSummary.main_process.map((step, idx) => (
                          <li key={idx} className="flex items-start gap-3 px-4 py-3">
                            <span
                              aria-hidden="true"
                              className="mt-0.5 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-border bg-accent-wash text-[12px] font-semibold text-accent"
                            >
                              {idx + 1}
                            </span>
                            <div className="min-w-0 flex-1">
                              <p className="text-[14.5px] leading-relaxed text-text">{step.text}</p>
                              <EvidenceChips projectId={projectId} items={step.evidence} />
                            </div>
                          </li>
                        ))}
                      </ol>
                    </Panel>

                    <div className="space-y-4">
                      <Panel>
                        <PanelHeader
                          title="What teams can do"
                          description="Everyday actions supported by the application."
                        />
                        <ul className="divide-y divide-border">
                          {plainSummary.capabilities.map((cap, idx) => (
                            <li key={idx} className="flex items-start gap-2.5 px-4 py-3">
                              <ListChecks
                                className="mt-0.5 h-4 w-4 shrink-0 text-accent"
                                strokeWidth={1.75}
                              />
                              <div className="min-w-0 flex-1">
                                <p className="text-[14.5px] font-medium text-text">{cap.text}</p>
                                <EvidenceChips projectId={projectId} items={cap.evidence} />
                              </div>
                            </li>
                          ))}
                        </ul>
                      </Panel>

                      <Panel>
                        <PanelHeader
                          title="Key business rules"
                          description="Core safeguards checked before orders, stock, or bills move forward."
                        />
                        <ul className="divide-y divide-border">
                          {plainSummary.key_rules.length === 0 ? (
                            <li className="px-4 py-3 text-[13px] text-text-muted">
                              No verified key rules were confirmed for this repository.
                            </li>
                          ) : (
                            plainSummary.key_rules.map((rule, idx) => (
                              <li key={idx} className="flex items-start gap-2.5 px-4 py-3">
                                <ShieldCheck
                                  className="mt-0.5 h-4 w-4 shrink-0 text-accent"
                                  strokeWidth={1.75}
                                />
                                <div className="min-w-0 flex-1">
                                  <p className="text-[14.5px] leading-relaxed text-text">
                                    {rule.text}
                                  </p>
                                  <EvidenceChips projectId={projectId} items={rule.evidence} />
                                </div>
                              </li>
                            ))
                          )}
                        </ul>
                      </Panel>
                    </div>
                  </div>

                  {plainSummary.roles.length > 0 ? (
                    <Panel>
                      <PanelHeader
                        title="Roles & permissions"
                        description="Who can approve, ship, or change records, and what is blocked."
                      />
                      <div className="grid gap-4 p-4 sm:grid-cols-2 lg:grid-cols-3">
                        {plainSummary.roles.map((role) => (
                          <div
                            key={role.name}
                            className="flex flex-col justify-between rounded-panel border border-border bg-surface-subtle/40 p-3.5"
                          >
                            <div className="space-y-2.5">
                              <p className="text-[14px] font-semibold text-text">{role.name}</p>
                              {role.can_do.length > 0 ? (
                                <div className="space-y-1.5">
                                  <p className="text-[11px] font-semibold uppercase tracking-wide text-text-muted">
                                    Can do
                                  </p>
                                  {role.can_do.map((stmt, idx) => (
                                    <div key={idx} className="space-y-1">
                                      <p className="flex items-start gap-1.5 text-[13px] text-text-secondary">
                                        <CheckCircle2
                                          className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600"
                                          strokeWidth={1.75}
                                        />
                                        <span>{stmt.text}</span>
                                      </p>
                                      <EvidenceChips projectId={projectId} items={stmt.evidence} />
                                    </div>
                                  ))}
                                </div>
                              ) : null}
                              {role.cannot_do.length > 0 ? (
                                <div className="space-y-1.5 pt-1">
                                  <p className="text-[11px] font-semibold uppercase tracking-wide text-text-muted">
                                    Cannot do
                                  </p>
                                  {role.cannot_do.map((stmt, idx) => (
                                    <div key={idx} className="space-y-1">
                                      <p className="flex items-start gap-1.5 text-[13px] text-text-secondary">
                                        <XCircle
                                          className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600"
                                          strokeWidth={1.75}
                                        />
                                        <span>{stmt.text}</span>
                                      </p>
                                      <EvidenceChips projectId={projectId} items={stmt.evidence} />
                                    </div>
                                  ))}
                                </div>
                              ) : null}
                            </div>
                          </div>
                        ))}
                      </div>
                    </Panel>
                  ) : null}

                  {plainSummary.unconfirmed.length > 0 ? (
                    <Panel>
                      <PanelHeader
                        title="Needs confirmation"
                        description="Areas that could not be verified directly from the analyzed code."
                      />
                      <ul className="divide-y divide-border">
                        {plainSummary.unconfirmed.map((note, idx) => (
                          <li key={idx} className="flex items-start gap-2.5 px-4 py-3">
                            <AlertCircle
                              className="mt-0.5 h-4 w-4 shrink-0 text-amber-600"
                              strokeWidth={1.75}
                            />
                            <p className="text-[13px] text-text-secondary">{note}</p>
                          </li>
                        ))}
                      </ul>
                    </Panel>
                  ) : null}
                </section>
              ) : (
                <Panel className="border-accent/25 bg-accent-tint shadow-elev-1">
                  <PanelHeader
                    title="Functional Brief Overview"
                    description="Verified overview of what this application does."
                    actions={
                      canModify ? (
                        <button
                          type="button"
                          disabled={regenerateSummaryMutation.isPending}
                          onClick={() => regenerateSummaryMutation.mutate()}
                          title="Generate plain-language summary"
                          aria-label="Generate summary"
                          className="inline-flex h-7 items-center gap-1.5 rounded-control border border-border bg-surface px-2.5 text-[12px] font-medium text-text-secondary shadow-elev-1 transition-colors duration-[var(--motion-fast)] hover:bg-surface-subtle hover:text-text disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          <RefreshCw
                            className={`h-3.5 w-3.5 ${regenerateSummaryMutation.isPending ? "animate-spin" : ""}`}
                            strokeWidth={1.75}
                          />
                          {regenerateSummaryMutation.isPending
                            ? "Generating..."
                            : "Generate summary"}
                        </button>
                      ) : null
                    }
                  />
                  <p className="px-5 py-4 text-[14px] text-text-secondary">
                    {data.brief.purpose ||
                      "No plain-language summary is available yet. Generate one from the analyzed codebase."}
                  </p>
                </Panel>
              )}

              {/* 2. Stat tiles */}
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
                {[
                  { label: "Modules", count: data.modules.length, icon: Layers },
                  { label: "Business Rules", count: data.rules.length, icon: ShieldAlert },
                  { label: "Roles & permissions", count: data.roles.length, icon: Users },
                  {
                    label: "Workflows",
                    count: data.workflows?.length || data.brief.key_workflows?.length || 0,
                    icon: Workflow,
                  },
                  { label: "Integrations", count: data.integrations.length, icon: Plug },
                ].map((stat, idx) => {
                  const Icon = stat.icon;
                  return (
                    <Panel
                      key={stat.label}
                      className="sw-stagger-item flex items-center justify-between p-4"
                      style={
                        { "--stagger-delay": `${Math.min(idx, 7) * 40}ms` } as React.CSSProperties
                      }
                    >
                      <div>
                        <p className="text-[12px] font-medium text-text-muted">{stat.label}</p>
                        <p className="mt-1 text-[24px] font-semibold leading-8 text-text">
                          <CountUpNumber value={stat.count} />
                        </p>
                      </div>
                      <span className="flex h-9 w-9 items-center justify-center rounded-control border border-border bg-accent-wash/60 text-accent">
                        <Icon className="h-[18px] w-[18px]" strokeWidth={1.75} />
                      </span>
                    </Panel>
                  );
                })}
              </div>

              {data.brief.technical_snapshot?.has_fallback_files ? (
                <PartialFailureBanner
                  title="Partial language support detected"
                  detail="Some files used the generic fallback parser rather than framework-specific extractors. Items derived from fallback files are labeled with lower confidence."
                />
              ) : null}

              {/* 3. Collapsed Details and evidence */}
              <details className="rounded-panel border border-border bg-surface shadow-elev-1">
                <summary className="flex cursor-pointer items-center justify-between px-4 py-3 text-[14px] font-semibold text-text">
                  <span>Details and evidence</span>
                  <ChevronDown className="h-4 w-4 text-text-muted" strokeWidth={1.75} />
                </summary>
                <div className="sw-accordion-body space-y-6 border-t border-border p-4">
                  <div className="grid gap-6 lg:grid-cols-2">
                    <Panel>
                      <PanelHeader
                        title="Major Business Capabilities & Workflows"
                        description="Core capabilities and end-to-end journeys traced from the codebase."
                      />
                      <div className="space-y-4 p-4">
                        <div>
                          <h3 className="text-[13px] font-semibold text-text">Capabilities</h3>
                          <ul className="mt-1.5 list-disc space-y-1 pl-5 text-[13px] text-text-secondary">
                            {(data.brief.major_capabilities || []).map((cap, idx) => (
                              <li key={idx}>{cap}</li>
                            ))}
                          </ul>
                        </div>
                        <div>
                          <h3 className="text-[13px] font-semibold text-text">Key Workflows</h3>
                          {(data.workflows || []).length > 0 ? (
                            <div className="mt-2 space-y-2.5">
                              {(data.workflows || []).slice(0, 8).map((wf, idx) => (
                                <div
                                  key={idx}
                                  className="rounded-control border border-border p-2.5"
                                >
                                  <p className="text-[13px] font-medium text-text">{wf.title}</p>
                                  <p className="text-[12px] text-text-secondary">{wf.summary}</p>
                                  <EvidenceChips projectId={projectId} items={wf.evidence} />
                                </div>
                              ))}
                            </div>
                          ) : (
                            <ul className="mt-1.5 list-disc space-y-1 pl-5 text-[13px] text-text-secondary">
                              {(data.brief.key_workflows || []).map((wf, idx) => (
                                <li key={idx}>{wf}</li>
                              ))}
                            </ul>
                          )}
                        </div>
                      </div>
                    </Panel>

                    <Panel>
                      <PanelHeader
                        title="Modules & Sub-modules"
                        description="Business domains detected in the repository."
                      />
                      <div className="grid gap-3 p-4 sm:grid-cols-2">
                        {data.modules.map((mod, idx) => (
                          <Panel
                            key={mod.title}
                            interactive
                            className="sw-stagger-item flex flex-col justify-between p-4"
                            style={
                              {
                                "--stagger-delay": `${Math.min(idx, 7) * 40}ms`,
                              } as React.CSSProperties
                            }
                          >
                            <div>
                              <div className="flex items-start justify-between gap-2">
                                <div className="flex min-w-0 items-center gap-2">
                                  <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-control bg-accent-wash text-accent">
                                    <Layers className="h-4 w-4" strokeWidth={1.75} />
                                  </span>
                                  <p className="truncate text-[14px] font-semibold text-text">
                                    {mod.title}
                                  </p>
                                </div>
                                <Link
                                  href={`/projects/${projectId}/knowledge?module=${encodeURIComponent(mod.title)}`}
                                  className="shrink-0 text-[12px] font-medium text-accent hover:underline"
                                >
                                  View
                                </Link>
                              </div>
                              {mod.summary?.trim() ? (
                                <p className="mt-2 text-[13px] text-text-secondary">
                                  {mod.summary}
                                </p>
                              ) : null}
                            </div>
                            <EvidenceChips projectId={projectId} items={mod.evidence} />
                          </Panel>
                        ))}
                      </div>
                    </Panel>

                    <Panel>
                      <PanelHeader
                        title="Roles & permissions"
                        description="Authorization policies enforced in code."
                      />
                      <div className="divide-y divide-border">
                        {data.roles.length === 0 ? (
                          <p className="p-4 text-[13px] text-text-muted">
                            No explicit role guards extracted.
                          </p>
                        ) : (
                          data.roles.slice(0, 8).map((r, i) => (
                            <div key={i} className="flex items-start gap-3 p-4">
                              <span
                                className="mt-0.5 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-border bg-accent-wash text-[11px] font-semibold uppercase text-accent"
                                aria-hidden="true"
                              >
                                {r.title.slice(0, 2)}
                              </span>
                              <div className="min-w-0 flex-1">
                                <p className="text-[13px] font-semibold text-text">{r.title}</p>
                                <p className="mt-0.5 text-[13px] text-text-secondary">
                                  {r.summary}
                                </p>
                                <EvidenceChips projectId={projectId} items={r.evidence} />
                              </div>
                            </div>
                          ))
                        )}
                      </div>
                    </Panel>

                    <Panel>
                      <PanelHeader
                        title="Key Business Rules"
                        description="Validations and constraints enforced at runtime."
                      />
                      <div className="divide-y divide-border">
                        {data.rules.length === 0 ? (
                          <p className="p-4 text-[13px] text-text-muted">
                            No business rules extracted.
                          </p>
                        ) : (
                          data.rules.slice(0, 8).map((rule, i) => (
                            <div key={i} className="p-4">
                              <p className="text-[13px] font-semibold text-text">{rule.title}</p>
                              <p className="mt-0.5 text-[13px] text-text-secondary">
                                {rule.summary}
                              </p>
                              <EvidenceChips projectId={projectId} items={rule.evidence} />
                            </div>
                          ))
                        )}
                      </div>
                    </Panel>

                    <Panel>
                      <PanelHeader
                        title="Data Model Overview"
                        description="Business entities identified in code."
                      />
                      <div className="divide-y divide-border">
                        {data.entities.length === 0 ? (
                          <p className="p-4 text-[13px] text-text-muted">No entities extracted.</p>
                        ) : (
                          data.entities.slice(0, 8).map((ent, i) => (
                            <div key={i} className="p-4">
                              <p className="text-[13px] font-semibold text-text">{ent.title}</p>
                              <p className="mt-0.5 text-[13px] text-text-secondary">
                                {ent.summary}
                              </p>
                              <EvidenceChips projectId={projectId} items={ent.evidence} />
                            </div>
                          ))
                        )}
                      </div>
                    </Panel>

                    <Panel>
                      <PanelHeader
                        title="Integrations & Notifications"
                        description="External triggers and outbound events."
                      />
                      <div className="divide-y divide-border">
                        {data.integrations.length === 0 ? (
                          <p className="p-4 text-[13px] text-text-muted">
                            No external integrations extracted.
                          </p>
                        ) : (
                          data.integrations.slice(0, 8).map((integ, i) => (
                            <div key={i} className="p-4">
                              <p className="text-[13px] font-semibold text-text">{integ.title}</p>
                              <p className="mt-0.5 text-[13px] text-text-secondary">
                                {integ.summary}
                              </p>
                              <EvidenceChips projectId={projectId} items={integ.evidence} />
                            </div>
                          ))
                        )}
                      </div>
                    </Panel>

                    <Panel className="lg:col-span-2">
                      <PanelHeader
                        title="Inter-Module Dependencies"
                        description="How business modules and user interfaces depend on downstream services."
                      />
                      <div className="divide-y divide-border">
                        {(data.dependencies || []).length === 0 ? (
                          <p className="p-4 text-[13px] text-text-muted">
                            No cross-module dependencies extracted.
                          </p>
                        ) : (
                          (data.dependencies || []).slice(0, 10).map((dep, i) => (
                            <div
                              key={i}
                              className="flex flex-wrap items-center justify-between gap-2 p-4"
                            >
                              <div className="text-[13px]">
                                <span className="font-medium text-text">{dep.source}</span>{" "}
                                <span className="text-text-muted">depends on</span>{" "}
                                <span className="font-medium text-text">{dep.target}</span>{" "}
                                <Badge tone="neutral">{dep.relationship}</Badge>
                              </div>
                              <EvidenceChips projectId={projectId} items={dep.evidence} />
                            </div>
                          ))
                        )}
                      </div>
                    </Panel>
                  </div>

                  <div className="rounded-panel border border-border bg-surface-subtle/50 p-4">
                    <h2 className="text-[13px] font-semibold text-text">Technical snapshot</h2>
                    <div className="mt-3 grid gap-4 text-[13px] sm:grid-cols-4">
                      <div>
                        <p className="text-[12px] text-text-muted">Languages</p>
                        <p className="mt-0.5 font-medium text-text">
                          {(data.brief.technical_snapshot?.languages || []).join(", ") || "Unknown"}
                        </p>
                      </div>
                      <div>
                        <p className="text-[12px] text-text-muted">Frameworks</p>
                        <p className="mt-0.5 font-medium text-text">
                          {(data.brief.technical_snapshot?.frameworks || []).join(", ") ||
                            "Generic"}
                        </p>
                      </div>
                      <div>
                        <p className="text-[12px] text-text-muted">Indexed files</p>
                        <p className="mt-0.5 font-medium tabular-nums text-text">
                          {data.brief.technical_snapshot?.file_count ?? 0}
                        </p>
                      </div>
                      <div>
                        <p className="text-[12px] text-text-muted">Pinned commit</p>
                        <p className="mt-0.5 break-all font-mono text-text">
                          {data.analyzed_commit_sha || "unindexed"}
                        </p>
                      </div>
                    </div>
                  </div>
                </div>
              </details>
            </>
          )}
        </div>
      )}
    </AppShell>
  );
}
