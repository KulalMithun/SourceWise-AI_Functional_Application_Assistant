"use client";

import React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  ChevronDown,
  FileText,
  GitBranch,
  Layers,
  MessageSquare,
  Plug,
  ShieldCheck,
  Users,
  Workflow,
} from "lucide-react";
import { ApiProblemError, apiRequest } from "@/lib/api-client";
import { shortSha } from "@/lib/utils";
import { AppShell } from "@/components/shell/AppShell";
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

interface EvidenceItem {
  file_path: string;
  symbol_name?: string | null;
  line_start: number;
  line_end: number;
  snippet: string;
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
    technical_snapshot?: {
      languages?: string[];
      frameworks?: string[];
      file_count?: number;
      commit_sha?: string;
      has_fallback_files?: boolean;
    };
  };
  modules: Array<{ title: string; summary: string; evidence: EvidenceItem[] }>;
  workflows?: Array<{ title: string; summary: string; module: string; evidence: EvidenceItem[] }>;
  roles: Array<{ title: string; summary: string; module: string; evidence: EvidenceItem[] }>;
  rules: Array<{ title: string; summary: string; module: string; evidence: EvidenceItem[] }>;
  entities: Array<{ title: string; summary: string; module: string; evidence: EvidenceItem[] }>;
  integrations: Array<{ title: string; summary: string; module: string; evidence: EvidenceItem[] }>;
  dependencies?: Array<{
    source: string;
    target: string;
    relationship: string;
    evidence: EvidenceItem[];
  }>;
}

function EvidenceChips({ projectId, items }: { projectId: string; items: EvidenceItem[] }) {
  if (!items.length) return null;
  return (
    <div className="mt-2 flex flex-wrap gap-1.5">
      {items.slice(0, 3).map((ev, idx) => (
        <Link
          key={`${ev.file_path}-${idx}`}
          href={`/projects/${projectId}/qa?file=${encodeURIComponent(ev.file_path)}&line=${ev.line_start}`}
          className="inline-flex items-center rounded-control border border-border bg-surface-subtle px-2 py-0.5 font-mono text-[11px] text-accent hover:underline"
        >
          {ev.file_path}:L{ev.line_start}
        </Link>
      ))}
    </div>
  );
}

export default function ProjectBriefPage() {
  const params = useParams<{ id: string }>();
  const projectId = params.id;

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["project-brief", projectId],
    queryFn: () => apiRequest<BriefResponse>(`/projects/${projectId}/brief`),
    enabled: Boolean(projectId),
  });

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
            <div>
              <div className="flex items-center gap-2.5">
                <h1 className="text-[24px] font-semibold leading-8 text-text">
                  {data.project_name}
                </h1>
                <StatusBadge status={data.status} />
                <Badge tone="neutral">commit {shortSha(data.analyzed_commit_sha)}</Badge>
              </div>
              <p className="prose-measure mt-1 text-[14px] text-text-secondary">
                {data.brief.purpose ||
                  "Analyze the repository to populate the functional overview."}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Link
                href={`/projects/${projectId}/qa`}
                className="inline-flex min-h-[44px] lg:min-h-[40px] [@media(pointer:coarse)]:min-h-[44px] items-center gap-2 rounded-control bg-accent-solid px-4 text-[13px] font-medium text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.22),var(--shadow-1)] transition-colors duration-[var(--motion-fast)] hover:bg-accent-solid-hover"
              >
                <MessageSquare className="h-[18px] w-[18px]" strokeWidth={1.75} />
                Ask Q&A
              </Link>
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

          {data.status === "ready" ? (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
              {[
                { label: "Modules", count: data.modules.length, icon: Layers },
                { label: "Business Rules", count: data.rules.length, icon: ShieldCheck },
                { label: "Roles & Guards", count: data.roles.length, icon: Users },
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
          ) : null}

          {data.brief.technical_snapshot?.has_fallback_files ? (
            <PartialFailureBanner
              title="Partial language support detected"
              detail="Some files used the generic fallback parser rather than framework-specific extractors. Items derived from fallback files are labeled with lower confidence."
            />
          ) : null}

          {data.status !== "ready" ? (
            <EmptyState
              title="Repository ingestion has not completed"
              description="Open the ingestion status view to watch progress or start analysis."
            />
          ) : (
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
                        {(data.workflows || []).slice(0, 6).map((wf, idx) => (
                          <div key={idx} className="rounded-control border border-border p-2.5">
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
                  description="Detected functional boundaries."
                />
                <div className="grid gap-3 p-4 sm:grid-cols-2">
                  {data.modules.map((mod, idx) => (
                    <Panel
                      key={mod.title}
                      interactive
                      className="sw-stagger-item flex flex-col justify-between p-4"
                      style={
                        { "--stagger-delay": `${Math.min(idx, 7) * 40}ms` } as React.CSSProperties
                      }
                    >
                      <div>
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-control bg-accent-wash text-accent">
                              <Layers className="h-4 w-4" strokeWidth={1.75} />
                            </span>
                            <p className="text-[14px] font-semibold text-text">{mod.title}</p>
                          </div>
                          <Link
                            href={`/projects/${projectId}/knowledge?module=${encodeURIComponent(mod.title)}`}
                            className="shrink-0 text-[12px] font-medium text-accent hover:underline"
                          >
                            View
                          </Link>
                        </div>
                        <p className="mt-2 text-[13px] text-text-secondary">{mod.summary}</p>
                      </div>
                      <EvidenceChips projectId={projectId} items={mod.evidence} />
                    </Panel>
                  ))}
                </div>
              </Panel>

              <Panel>
                <PanelHeader
                  title="User Roles & Guards"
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
                          <p className="mt-0.5 text-[13px] text-text-secondary">{r.summary}</p>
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
                    <p className="p-4 text-[13px] text-text-muted">No business rules extracted.</p>
                  ) : (
                    data.rules.slice(0, 8).map((rule, i) => (
                      <div key={i} className="p-4">
                        <p className="text-[13px] font-semibold text-text">{rule.title}</p>
                        <p className="mt-0.5 text-[13px] text-text-secondary">{rule.summary}</p>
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
                        <p className="mt-0.5 text-[13px] text-text-secondary">{ent.summary}</p>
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
                        <p className="mt-0.5 text-[13px] text-text-secondary">{integ.summary}</p>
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
          )}

          {/* Collapsed Technical Snapshot */}
          <details className="rounded-panel border border-border bg-surface shadow-elev-1">
            <summary className="flex cursor-pointer items-center justify-between px-4 py-3 text-[13px] font-semibold text-text">
              <span>Technical snapshot (collapsed by default)</span>
              <ChevronDown className="h-4 w-4 text-text-muted" strokeWidth={1.75} />
            </summary>
            <div className="sw-accordion-body grid gap-4 border-t border-border p-4 text-[13px] sm:grid-cols-4">
              <div>
                <p className="text-[12px] text-text-muted">Languages</p>
                <p className="mt-0.5 font-medium text-text">
                  {(data.brief.technical_snapshot?.languages || []).join(", ") || "Unknown"}
                </p>
              </div>
              <div>
                <p className="text-[12px] text-text-muted">Frameworks</p>
                <p className="mt-0.5 font-medium text-text">
                  {(data.brief.technical_snapshot?.frameworks || []).join(", ") || "Generic"}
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
                <p className="mt-0.5 font-mono text-text">
                  {data.analyzed_commit_sha || "unindexed"}
                </p>
              </div>
            </div>
          </details>
        </div>
      )}
    </AppShell>
  );
}
