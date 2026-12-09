"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, Circle, FileText, RefreshCw, XCircle } from "lucide-react";
import { API_BASE_URL, ApiProblemError, apiRequest } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import { formatRelativeTime, shortSha } from "@/lib/utils";
import { AppShell } from "@/components/shell/AppShell";
import { Badge, StatusBadge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Panel, PanelHeader } from "@/components/ui/Card";
import { EmptyState, ErrorState, LoadingSkeleton } from "@/components/ui/StatePanels";

interface StageItem {
  id: string;
  stage_name: string;
  stage_order: number;
  status: string;
  attempt_count: number;
  duration_ms?: number | null;
  detail_message?: string | null;
  error_message?: string | null;
  started_at?: string | null;
}

interface IngestionRunItem {
  id: string;
  project_id: string;
  branch: string;
  commit_sha?: string | null;
  status: string;
  error_message?: string | null;
  llm_provider?: string | null;
  llm_model?: string | null;
  embedding_provider?: string | null;
  embedding_model?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  created_at: string;
  stages: StageItem[];
}

function formatElapsed(startIso?: string | null, endIso?: string | null): string | null {
  if (!startIso) return null;
  const startMs = new Date(startIso).getTime();
  const endMs = endIso ? new Date(endIso).getTime() : Date.now();
  if (Number.isNaN(startMs) || Number.isNaN(endMs)) return null;
  const sec = Math.max(0, Math.round((endMs - startMs) / 1000));
  return `${sec}s`;
}

export default function ProjectIngestionPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const searchParams = useSearchParams();
  const projectId = params.id;
  const { user } = useAuth();
  const queryClient = useQueryClient();

  const [liveRun, setLiveRun] = useState<IngestionRunItem | null>(null);
  const [resyncTriggered, setResyncTriggered] = useState(false);

  const runsQuery = useQuery({
    queryKey: ["ingestions", projectId],
    queryFn: () => apiRequest<IngestionRunItem[]>(`/projects/${projectId}/ingestions`),
    refetchInterval: (query) => {
      const first = query.state.data?.[0];
      return first && ["queued", "running"].includes(first.status) ? 2000 : false;
    },
  });

  const shouldAutoRedirect = resyncTriggered || searchParams.get("redirect") === "brief";
  const activeRunId = searchParams.get("run") || runsQuery.data?.[0]?.id || null;
  const activeRun =
    liveRun && liveRun.id === activeRunId
      ? liveRun
      : runsQuery.data?.find((r) => r.id === activeRunId) || null;

  useEffect(() => {
    if (!shouldAutoRedirect || !activeRun || activeRun.status !== "completed") return;
    const timer = window.setTimeout(() => {
      void queryClient.invalidateQueries({ queryKey: ["project-brief", projectId] });
      void queryClient.invalidateQueries({ queryKey: ["projects-nav"] });
      router.push(`/projects/${projectId}`);
    }, 650);
    return () => window.clearTimeout(timer);
  }, [shouldAutoRedirect, activeRun, projectId, router, queryClient]);

  useEffect(() => {
    if (!activeRunId) return;
    if (activeRun && ["completed", "failed", "cancelled"].includes(activeRun.status)) return;

    const es = new EventSource(
      `${API_BASE_URL}/projects/${projectId}/ingestions/${activeRunId}/events`,
      { withCredentials: true }
    );
    es.onmessage = (evt) => {
      try {
        const parsed = JSON.parse(evt.data) as { type: string; run?: IngestionRunItem };
        if (parsed.run) {
          setLiveRun(parsed.run);
          if (["completed", "failed", "cancelled"].includes(parsed.run.status)) {
            void queryClient.invalidateQueries({ queryKey: ["ingestions", projectId] });
            void queryClient.invalidateQueries({ queryKey: ["project-brief", projectId] });
            void queryClient.invalidateQueries({ queryKey: ["projects-nav"] });
            es.close();
          }
        }
      } catch {
        // Ignore malformed heartbeat
      }
    };
    es.onerror = () => {
      es.close();
    };
    return () => es.close();
  }, [activeRunId, projectId, activeRun, queryClient]);

  const cancelMutation = useMutation({
    mutationFn: (runId: string) =>
      apiRequest<IngestionRunItem>(`/projects/${projectId}/ingestions/${runId}/cancel`, {
        method: "POST",
      }),
    onSuccess: (updated) => {
      setLiveRun(updated);
      void queryClient.invalidateQueries({ queryKey: ["ingestions", projectId] });
    },
  });

  const retryMutation = useMutation({
    mutationFn: (runId: string) =>
      apiRequest<IngestionRunItem>(`/projects/${projectId}/ingestions/${runId}/retry`, {
        method: "POST",
      }),
    onSuccess: (updated) => {
      setLiveRun(updated);
      void queryClient.invalidateQueries({ queryKey: ["ingestions", projectId] });
    },
  });

  const resyncMutation = useMutation({
    mutationFn: () =>
      apiRequest<IngestionRunItem>(`/projects/${projectId}/resync`, { method: "POST" }),
    onSuccess: (created) => {
      setLiveRun(created);
      setResyncTriggered(true);
      router.replace(`/projects/${projectId}/ingestion?run=${created.id}&redirect=brief`);
      void queryClient.invalidateQueries({ queryKey: ["ingestions", projectId] });
    },
  });

  const canModify = user?.role !== "viewer";
  const completedCount = activeRun?.stages.filter((s) => s.status === "completed").length || 0;
  const totalStages = activeRun?.stages.length || 9;
  const pct = Math.round((completedCount / Math.max(1, totalStages)) * 100);

  return (
    <AppShell projectId={projectId}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-[20px] font-semibold text-text">Ingestion & Analysis Pipeline</h1>
            <p className="text-[13px] text-text-secondary">
              Track per-stage repository parsing, dependency graph construction, enrichment, and
              indexing.
            </p>
          </div>
          {canModify ? (
            <Button
              variant="secondary"
              disabled={resyncMutation.isPending}
              onClick={() => resyncMutation.mutate()}
            >
              <RefreshCw className="h-4 w-4" strokeWidth={1.5} />
              Trigger Re-sync
            </Button>
          ) : null}
        </div>

        {runsQuery.isLoading ? (
          <LoadingSkeleton rows={4} />
        ) : runsQuery.error ? (
          <ErrorState
            detail={
              runsQuery.error instanceof ApiProblemError
                ? runsQuery.error.detail
                : "Failed to load ingestion runs."
            }
            requestId={
              runsQuery.error instanceof ApiProblemError ? runsQuery.error.requestId : null
            }
          />
        ) : !activeRun ? (
          <EmptyState
            title="No ingestion runs yet"
            description="Trigger a repository sync to parse code and extract functional knowledge."
            actionLabel={canModify ? "Start Ingestion" : undefined}
            onAction={canModify ? () => resyncMutation.mutate() : undefined}
          />
        ) : (
          <Panel>
            <PanelHeader
              title={`Run ${activeRun.id.slice(0, 8)} (${activeRun.branch})`}
              description={`Started ${formatRelativeTime(activeRun.created_at)} · Commit ${shortSha(activeRun.commit_sha)}${
                formatElapsed(activeRun.started_at, activeRun.completed_at)
                  ? ` · Elapsed ${formatElapsed(activeRun.started_at, activeRun.completed_at)}`
                  : ""
              }`}
              actions={
                <div className="flex flex-wrap items-center gap-2">
                  {activeRun.llm_provider && activeRun.llm_model ? (
                    <Badge tone="neutral">
                      {activeRun.llm_provider} · {activeRun.llm_model}
                    </Badge>
                  ) : null}
                  {activeRun.embedding_model ? (
                    <Badge tone="neutral">emb: {activeRun.embedding_model}</Badge>
                  ) : null}
                  <StatusBadge status={activeRun.status} />
                  {canModify && ["queued", "running"].includes(activeRun.status) ? (
                    <Button
                      size="sm"
                      variant="danger"
                      onClick={() => cancelMutation.mutate(activeRun.id)}
                    >
                      Cancel
                    </Button>
                  ) : null}
                  {canModify && ["failed", "cancelled"].includes(activeRun.status) ? (
                    <Button
                      size="sm"
                      variant="primary"
                      onClick={() => retryMutation.mutate(activeRun.id)}
                    >
                      Retry & Resume
                    </Button>
                  ) : null}
                </div>
              }
            />

            <div className="space-y-4 p-4">
              {/* Determinate progress bar */}
              <div className="space-y-1.5">
                <div className="flex justify-between text-[12px] text-text-secondary tabular-nums">
                  <span>Pipeline progress</span>
                  <span>
                    {completedCount}/{totalStages} stages ({pct}%)
                  </span>
                </div>
                <div
                  className="h-2.5 w-full overflow-hidden rounded-full bg-surface-subtle"
                  role="progressbar"
                  aria-valuenow={pct}
                  aria-valuemin={0}
                  aria-valuemax={100}
                >
                  <div
                    className="h-full rounded-full bg-accent transition-[width] duration-[var(--motion-slow)] ease-[var(--motion-ease)]"
                    style={{ width: `${pct}%` }}
                  />
                </div>
              </div>

              {activeRun.stages.some(
                (st) =>
                  st.status === "running" &&
                  st.detail_message &&
                  st.detail_message.toLowerCase().includes("rate limit")
              ) ? (
                <div
                  role="status"
                  className="rounded-control border border-warning/40 bg-warning-bg px-3 py-2 text-[13px] text-text"
                >
                  Waiting for provider rate limit. The job is queued with backoff and will resume
                  automatically.
                </div>
              ) : null}

              {activeRun.error_message ? (
                <div
                  role="alert"
                  className="rounded-control border border-danger/30 bg-danger-bg p-3 text-[13px] text-danger"
                >
                  {activeRun.error_message}
                </div>
              ) : null}

              <div className="divide-y divide-border rounded-panel border border-border">
                {activeRun.stages.map((st) => (
                  <div
                    key={st.id}
                    className="flex flex-wrap items-center justify-between gap-2 px-3 py-3 text-[13px]"
                  >
                    <div className="flex items-center gap-2.5">
                      {st.status === "completed" ? (
                        <CheckCircle2
                          className="h-[18px] w-[18px] text-success transition-transform duration-[var(--motion-fast)]"
                          strokeWidth={1.75}
                        />
                      ) : st.status === "failed" ? (
                        <XCircle className="h-[18px] w-[18px] text-danger" strokeWidth={1.75} />
                      ) : (
                        <Circle className="h-[18px] w-[18px] text-text-muted" strokeWidth={1.75} />
                      )}
                      <span className="font-mono font-medium text-text">{st.stage_name}</span>
                      {st.detail_message ? (
                        <span className="text-[12px] text-text-secondary">{st.detail_message}</span>
                      ) : null}
                    </div>
                    <div className="flex items-center gap-2 tabular-nums">
                      {st.attempt_count > 1 ? (
                        <Badge tone="warning">attempt {st.attempt_count}</Badge>
                      ) : null}
                      {typeof st.duration_ms === "number" ? (
                        <span className="text-[12px] text-text-muted">{st.duration_ms} ms</span>
                      ) : null}
                      <StatusBadge status={st.status} />
                    </div>
                  </div>
                ))}
              </div>

              {activeRun.stages.some(
                (st) => typeof st.duration_ms === "number" && st.duration_ms > 0
              ) ? (
                <div className="space-y-2 rounded-panel border border-border bg-surface-subtle/40 p-4">
                  <p className="text-[12px] font-semibold text-text">Stage duration breakdown</p>
                  {(() => {
                    const maxMs = Math.max(1, ...activeRun.stages.map((s) => s.duration_ms || 0));
                    return (
                      <div className="space-y-2">
                        {activeRun.stages
                          .filter((s) => typeof s.duration_ms === "number" && s.duration_ms > 0)
                          .map((st) => {
                            const barPct = Math.max(
                              4,
                              Math.round(((st.duration_ms || 0) / maxMs) * 100)
                            );
                            return (
                              <div key={`${st.id}-bar`} className="space-y-1 text-[12px]">
                                <div className="flex justify-between tabular-nums text-text-secondary">
                                  <span className="font-mono">{st.stage_name}</span>
                                  <span>{st.duration_ms} ms</span>
                                </div>
                                <div className="h-2 w-full overflow-hidden rounded-full bg-surface-subtle">
                                  <div
                                    className="h-full rounded-full bg-accent transition-[width] duration-[var(--motion-slow)] ease-[var(--motion-ease)]"
                                    style={{ width: `${barPct}%` }}
                                  />
                                </div>
                              </div>
                            );
                          })}
                      </div>
                    );
                  })()}
                </div>
              ) : null}

              {shouldAutoRedirect && activeRun.status === "completed" ? (
                <div
                  role="status"
                  className="flex items-center justify-between gap-2 rounded-control border border-success/30 bg-success-bg px-3 py-2 text-[13px] font-medium text-success"
                >
                  <span>Analysis complete. Redirecting to the Functional Brief...</span>
                </div>
              ) : null}
            </div>
          </Panel>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 rounded-panel border border-border bg-surface px-4 py-3 shadow-elev-1">
          <div className="flex items-center gap-2.5 text-[13px] text-text-secondary">
            <FileText className="h-4 w-4 shrink-0 text-accent" strokeWidth={1.75} />
            <span>
              {activeRun?.status === "completed"
                ? "This ingestion run has finished. Open the Functional Brief to inspect the plain-language summary and evidence."
                : "Jump to the Functional Brief view for the latest analyzed repository state."}
            </span>
          </div>
          <Link
            href={`/projects/${projectId}`}
            className="inline-flex min-h-[44px] lg:min-h-[40px] [@media(pointer:coarse)]:min-h-[44px] items-center gap-2 rounded-control bg-accent-solid px-4 text-[13px] font-medium text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.22),var(--shadow-1)] transition-colors duration-[var(--motion-fast)] hover:bg-accent-solid-hover"
          >
            Open Functional Brief
            <ArrowRight className="h-4 w-4" strokeWidth={1.75} />
          </Link>
        </div>
      </div>
    </AppShell>
  );
}
