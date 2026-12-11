"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, GitBranch, Plus, RefreshCw, ShieldCheck, Trash2 } from "lucide-react";
import { ApiProblemError, apiRequest, type Paginated, type ProjectItem } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import { formatRelativeTime, shortSha } from "@/lib/utils";
import { AppShell } from "@/components/shell/AppShell";
import { ProviderNotConfiguredNotice } from "@/components/shell/WorkspaceNotices";
import { Badge, StatusBadge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Panel, PanelHeader } from "@/components/ui/Card";
import { EmptyState, ErrorState, LoadingSkeleton } from "@/components/ui/StatePanels";

interface ValidateResponse {
  provider: "github" | "gitlab";
  repo_url: string;
  full_name: string;
  default_branch: string;
  approx_size_kb: number;
  is_private: boolean;
  latest_commit_sha: string | null;
  message: string;
}

export default function ProjectsPage() {
  const { user } = useAuth();
  const router = useRouter();
  const queryClient = useQueryClient();
  const [wizardOpen, setWizardOpen] = useState(false);

  const [name, setName] = useState("");
  const [provider, setProvider] = useState<"github" | "gitlab">("github");
  const [repoUrl, setRepoUrl] = useState("");
  const [gitlabBaseUrl, setGitlabBaseUrl] = useState("");
  const [branch, setBranch] = useState("");
  const [token, setToken] = useState("");
  const [validated, setValidated] = useState<ValidateResponse | null>(null);
  const [wizardError, setWizardError] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["projects"],
    queryFn: () => apiRequest<Paginated<ProjectItem>>("/projects?limit=50"),
  });

  const validateMutation = useMutation({
    mutationFn: () =>
      apiRequest<ValidateResponse>("/projects/validate", {
        method: "POST",
        body: JSON.stringify({
          provider,
          repo_url: repoUrl.trim(),
          branch: branch.trim() || null,
          token: token.trim() || null,
          gitlab_base_url:
            provider === "gitlab" && gitlabBaseUrl.trim() ? gitlabBaseUrl.trim() : null,
        }),
      }),
    onSuccess: (res) => {
      setValidated(res);
      setWizardError(null);
      if (!branch.trim()) setBranch(res.default_branch);
      if (!name.trim()) setName(res.full_name.split("/").pop() || res.full_name);
    },
    onError: (err) => {
      setValidated(null);
      setWizardError(err instanceof ApiProblemError ? err.detail : "Validation failed.");
    },
  });

  const createMutation = useMutation({
    mutationFn: () =>
      apiRequest<ProjectItem>("/projects", {
        method: "POST",
        body: JSON.stringify({
          name: name.trim(),
          provider,
          repo_url: repoUrl.trim(),
          branch: branch.trim() || null,
          token: token.trim() || null,
          gitlab_base_url:
            provider === "gitlab" && gitlabBaseUrl.trim() ? gitlabBaseUrl.trim() : null,
          auto_ingest: true,
        }),
      }),
    onSuccess: async (proj) => {
      await queryClient.invalidateQueries({ queryKey: ["projects"] });
      await queryClient.invalidateQueries({ queryKey: ["projects-nav"] });
      setWizardOpen(false);
      router.push(`/projects/${proj.id}/ingestion`);
    },
    onError: (err) => {
      setWizardError(err instanceof ApiProblemError ? err.detail : "Could not connect repository.");
    },
  });

  const resyncMutation = useMutation({
    mutationFn: (projectId: string) =>
      apiRequest<{ id: string }>(`/projects/${projectId}/resync`, { method: "POST" }),
    onSuccess: (run, projectId) => {
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      router.push(`/projects/${projectId}/ingestion?run=${run.id}&redirect=brief`);
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (projectId: string) =>
      apiRequest<void>(`/projects/${projectId}`, { method: "DELETE" }),
    onSuccess: async () => {
      setConfirmDeleteId(null);
      setDeleteError(null);
      await queryClient.invalidateQueries({ queryKey: ["projects"] });
      await queryClient.invalidateQueries({ queryKey: ["projects-nav"] });
    },
    onError: (err) => {
      setDeleteError(err instanceof ApiProblemError ? err.detail : "Failed to delete project.");
    },
  });

  const canModify = user?.role !== "viewer";
  const projects = data?.items || [];
  const latestProject = projects[0];
  const nameTooShort = repoUrl.trim().length > 0 && name.trim().length <= 2;

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-[24px] font-semibold leading-8 text-text">Connected Projects</h1>
            <p className="text-[13px] text-text-secondary">
              Select an analyzed repository to inspect its functional brief, ask Q&A, or run impact
              analysis.
            </p>
          </div>
          {canModify ? (
            <div className="flex flex-wrap items-center gap-2">
              {latestProject ? (
                <Button
                  variant="secondary"
                  disabled={resyncMutation.isPending}
                  onClick={() => resyncMutation.mutate(latestProject.id)}
                >
                  <RefreshCw className="h-4 w-4" strokeWidth={1.5} />
                  {resyncMutation.isPending ? "Re-syncing..." : "Re-sync"}
                </Button>
              ) : null}
              <Button variant="primary" onClick={() => setWizardOpen((o) => !o)}>
                <Plus className="h-4 w-4" strokeWidth={1.5} />
                Connect repository
              </Button>
            </div>
          ) : null}
        </div>

        <ProviderNotConfiguredNotice />

        {wizardOpen && canModify ? (
          <Panel>
            <PanelHeader
              title="Connect GitHub or GitLab Repository"
              description="Validate read-only access before starting ingestion."
            />
            <div className="grid gap-6 p-4 lg:grid-cols-3">
              <form
                autoComplete="off"
                onSubmit={(e) => e.preventDefault()}
                className="space-y-3 lg:col-span-2"
              >
                {wizardError ? (
                  <div
                    role="alert"
                    className="rounded-control border border-danger/30 bg-danger-bg p-3 text-[13px] text-danger"
                  >
                    {wizardError}
                  </div>
                ) : null}

                {validated ? (
                  <div
                    role="status"
                    className="flex items-start gap-2 rounded-control border border-success/30 bg-success-bg p-3 text-[13px] text-success"
                  >
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.5} />
                    <span>{validated.message}</span>
                  </div>
                ) : null}

                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="space-y-1">
                    <span className="block text-[13px] font-medium">Provider</span>
                    <div
                      role="group"
                      aria-label="Provider"
                      className="grid grid-cols-2 gap-1.5 rounded-control border border-border bg-surface-subtle p-1"
                    >
                      {(
                        [
                          { id: "github", label: "GitHub" },
                          { id: "gitlab", label: "GitLab" },
                        ] as const
                      ).map((opt) => (
                        <button
                          key={opt.id}
                          type="button"
                          aria-pressed={provider === opt.id}
                          onClick={() => {
                            setProvider(opt.id);
                            setValidated(null);
                          }}
                          className={`min-h-[36px] [@media(pointer:coarse)]:min-h-[44px] rounded-[6px] px-3 text-[13px] font-medium transition-colors duration-[var(--motion-fast)] ${
                            provider === opt.id
                              ? "bg-surface text-text shadow-elev-1"
                              : "text-text-secondary hover:text-text"
                          }`}
                        >
                          {opt.label}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="space-y-1">
                    <label htmlFor="wiz-name" className="block text-[13px] font-medium">
                      Project display name
                    </label>
                    <input
                      id="wiz-name"
                      name="project-display-name"
                      type="text"
                      autoComplete="off"
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="Northstar ERP"
                      className="min-h-[44px] md:h-9 md:min-h-0 w-full rounded-control border border-border bg-surface px-3 text-[16px] md:text-[13px]"
                    />
                    {nameTooShort ? (
                      <p className="text-[12px] text-danger">
                        Repository display name must be more than 2 characters.
                      </p>
                    ) : null}
                  </div>
                </div>

                <div className="space-y-1">
                  <label htmlFor="wiz-url" className="block text-[13px] font-medium">
                    HTTPS Repository URL
                  </label>
                  <input
                    id="wiz-url"
                    type="url"
                    value={repoUrl}
                    onChange={(e) => {
                      setRepoUrl(e.target.value);
                      setValidated(null);
                    }}
                    placeholder="https://github.com/org/enterprise-erp"
                    className="min-h-[44px] md:h-9 md:min-h-0 w-full rounded-control border border-border bg-surface px-3 text-[16px] md:text-[13px]"
                  />
                </div>

                {provider === "gitlab" ? (
                  <div className="space-y-1">
                    <label htmlFor="wiz-gl-base" className="block text-[13px] font-medium">
                      GitLab self-managed base URL (optional)
                    </label>
                    <input
                      id="wiz-gl-base"
                      type="url"
                      value={gitlabBaseUrl}
                      onChange={(e) => setGitlabBaseUrl(e.target.value)}
                      placeholder="https://gitlab.company.com"
                      className="min-h-[44px] md:h-9 md:min-h-0 w-full rounded-control border border-border bg-surface px-3 text-[16px] md:text-[13px]"
                    />
                  </div>
                ) : null}

                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="space-y-1">
                    <label htmlFor="wiz-branch" className="block text-[13px] font-medium">
                      Branch (optional, defaults to repo default)
                    </label>
                    <input
                      id="wiz-branch"
                      name="repo-branch-no-autofill"
                      type="text"
                      autoComplete="off"
                      data-lpignore="true"
                      data-1p-ignore="true"
                      value={branch}
                      onChange={(e) => setBranch(e.target.value)}
                      placeholder="main"
                      className="min-h-[44px] md:h-9 md:min-h-0 w-full rounded-control border border-border bg-surface px-3 text-[16px] md:text-[13px]"
                    />
                  </div>

                  <div className="space-y-1">
                    <label htmlFor="wiz-token" className="block text-[13px] font-medium">
                      Read-only Personal Access Token (optional for public)
                    </label>
                    <input
                      id="wiz-token"
                      name="repo-pat-no-autofill"
                      type="password"
                      autoComplete="new-password"
                      data-lpignore="true"
                      data-1p-ignore="true"
                      readOnly
                      onFocus={(e) => e.currentTarget.removeAttribute("readonly")}
                      value={token}
                      onChange={(e) => {
                        setToken(e.target.value);
                        setValidated(null);
                      }}
                      placeholder="Encrypted at rest; never logged"
                      className="min-h-[44px] md:h-9 md:min-h-0 w-full rounded-control border border-border bg-surface px-3 text-[16px] md:text-[13px]"
                    />
                  </div>
                </div>

                <div className="flex flex-col sm:flex-row flex-wrap items-stretch sm:items-center gap-2 pt-2">
                  <Button
                    variant="secondary"
                    className="w-full sm:w-auto"
                    disabled={!repoUrl.trim() || nameTooShort || validateMutation.isPending}
                    onClick={() => validateMutation.mutate()}
                  >
                    {validateMutation.isPending ? "Validating..." : "Validate connection"}
                  </Button>
                  <Button
                    variant="primary"
                    className="w-full sm:w-auto"
                    disabled={!validated || name.trim().length <= 2 || createMutation.isPending}
                    onClick={() => createMutation.mutate()}
                  >
                    {createMutation.isPending
                      ? "Starting ingestion..."
                      : "Connect & Start Ingestion"}
                  </Button>
                  <Button
                    variant="ghost"
                    className="w-full sm:w-auto"
                    onClick={() => setWizardOpen(false)}
                  >
                    Cancel
                  </Button>
                </div>
              </form>

              <div className="rounded-panel border border-border bg-surface-subtle p-4 text-[12px] text-text-secondary space-y-2">
                <div className="flex items-center gap-1.5 font-semibold text-text">
                  <ShieldCheck className="h-4 w-4 text-accent" strokeWidth={1.5} />
                  Minimum Token Scopes
                </div>
                <p>
                  <strong className="text-text">GitHub Fine-grained PAT:</strong>{" "}
                  <code className="font-mono">Contents: Read-only</code> and{" "}
                  <code className="font-mono">Metadata: Read-only</code> scoped to target
                  repositories.
                </p>
                <p>
                  <strong className="text-text">GitLab PAT / Project Token:</strong>{" "}
                  <code className="font-mono">read_repository</code> and{" "}
                  <code className="font-mono">read_api</code>.
                </p>
                <p className="text-text-muted">
                  Repository URLs are verified against SSRF rules (HTTPS only, no private/loopback
                  DNS).
                </p>
              </div>
            </div>
          </Panel>
        ) : null}

        {deleteError ? (
          <div
            role="alert"
            className="rounded-control border border-danger/30 bg-danger-bg p-3 text-[13px] text-danger"
          >
            {deleteError}
          </div>
        ) : null}

        {isLoading ? (
          <LoadingSkeleton rows={3} />
        ) : error ? (
          <ErrorState
            detail={error instanceof ApiProblemError ? error.detail : "Failed to load projects."}
            requestId={error instanceof ApiProblemError ? error.requestId : null}
            onRetry={() => void refetch()}
          />
        ) : projects.length === 0 ? (
          <EmptyState
            title="No assigned projects yet"
            description={
              canModify
                ? "Connect a GitHub or GitLab repository to generate its functional brief and start asking questions."
                : "Ask an administrator to assign you to one or more projects."
            }
            actionLabel={canModify ? "Connect repository" : undefined}
            onAction={canModify ? () => setWizardOpen(true) : undefined}
          />
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {projects.map((p) => (
              <Panel key={p.id} className="flex flex-col justify-between p-4">
                <div className="space-y-3">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <Link
                        href={`/projects/${p.id}`}
                        className="text-[16px] font-semibold text-text hover:text-accent hover:underline"
                      >
                        {p.name}
                      </Link>
                      <p className="mt-0.5 truncate font-mono text-[12px] text-text-muted">
                        {p.repo_url}
                      </p>
                    </div>
                    <StatusBadge status={p.status} />
                  </div>

                  <div className="flex flex-wrap items-center gap-2 text-[12px] text-text-secondary">
                    <Badge tone="neutral">{p.provider}</Badge>
                    <span className="inline-flex items-center gap-1 font-mono">
                      <GitBranch className="h-3.5 w-3.5" strokeWidth={1.5} />
                      {p.default_branch}
                    </span>
                    <span className="tabular-nums">
                      Analyzed commit{" "}
                      <code className="font-mono text-text">{shortSha(p.analyzed_commit_sha)}</code>
                      , {formatRelativeTime(p.analyzed_at)}
                    </span>
                    {typeof p.commits_behind === "number" && p.commits_behind > 0 ? (
                      <Badge tone="warning">{p.commits_behind} commits behind</Badge>
                    ) : null}
                    {p.needs_reindex ? <Badge tone="warning">Re-index required</Badge> : null}
                  </div>
                </div>

                <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
                  <div className="flex items-center gap-4 text-[12px] text-text-secondary tabular-nums">
                    <span>
                      <strong className="text-text">{p.module_count}</strong> modules
                    </span>
                    <span>
                      <strong className="text-text">{p.rule_count}</strong> rules
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {canModify ? (
                      <>
                        <Button
                          size="sm"
                          disabled={resyncMutation.isPending || deleteMutation.isPending}
                          onClick={() => resyncMutation.mutate(p.id)}
                        >
                          <RefreshCw className="h-3.5 w-3.5" strokeWidth={1.5} />
                          Re-sync
                        </Button>
                        {confirmDeleteId === p.id ? (
                          <div className="flex items-center gap-1.5 rounded-control border border-danger/30 bg-danger-bg/60 px-2 py-1">
                            <span className="text-[12px] font-medium text-danger">Delete?</span>
                            <Button
                              size="sm"
                              variant="danger"
                              loading={deleteMutation.isPending}
                              disabled={deleteMutation.isPending}
                              onClick={() => deleteMutation.mutate(p.id)}
                            >
                              Confirm
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              disabled={deleteMutation.isPending}
                              onClick={() => setConfirmDeleteId(null)}
                            >
                              Cancel
                            </Button>
                          </div>
                        ) : (
                          <Button
                            size="sm"
                            variant="danger"
                            aria-label={`Delete ${p.name}`}
                            disabled={deleteMutation.isPending}
                            onClick={() => {
                              setDeleteError(null);
                              setConfirmDeleteId(p.id);
                            }}
                          >
                            <Trash2 className="h-3.5 w-3.5" strokeWidth={1.5} />
                            Delete
                          </Button>
                        )}
                      </>
                    ) : null}
                    <Link
                      href={
                        p.status === "ready" ? `/projects/${p.id}` : `/projects/${p.id}/ingestion`
                      }
                      className="inline-flex min-h-[44px] lg:min-h-[36px] [@media(pointer:coarse)]:min-h-[44px] items-center rounded-control border border-border bg-surface-subtle px-3.5 text-[13px] font-medium text-text hover:border-border-strong"
                    >
                      {p.status === "ready" ? "Open Brief" : "View Ingestion"}
                    </Link>
                  </div>
                </div>
              </Panel>
            ))}
          </div>
        )}
      </div>
    </AppShell>
  );
}
