"use client";

import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Search } from "lucide-react";
import {
  ApiProblemError,
  apiRequest,
  type Paginated,
  type ProjectItem,
  type UserSummary,
} from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import { formatRelativeTime } from "@/lib/utils";
import { AppShell } from "@/components/shell/AppShell";
import { LLMProviderSettings } from "@/components/admin/LLMProviderSettings";
import { Badge, StatusBadge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Panel, PanelHeader } from "@/components/ui/Card";
import { DataTable } from "@/components/ui/DataTable";
import { SelectMenu } from "@/components/ui/SelectMenu";
import { ErrorState, LoadingSkeleton, NoPermissionState } from "@/components/ui/StatePanels";

interface UsageSummary {
  total_calls: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_cost_usd: number;
  cache_hits: number;
  by_project: Array<{
    project_id: string | null;
    project_name: string;
    calls: number;
    input_tokens: number;
    output_tokens: number;
    cost_usd: number;
  }>;
  by_provider?: Array<{
    provider: string;
    model: string;
    calls: number;
    input_tokens: number;
    output_tokens: number;
    cost_usd: number;
  }>;
}

interface AuditEntry {
  id: string;
  action: string;
  target_type: string;
  target_id: string | null;
  ip_address: string | null;
  created_at: string;
}

export default function AdminPage() {
  const { user } = useAuth();
  const queryClient = useQueryClient();

  const [newEmail, setNewEmail] = useState("");
  const [newName, setNewName] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState<"member" | "viewer" | "admin">("member");
  const [selectedProjectId, setSelectedProjectId] = useState("");
  const [selectedUserId, setSelectedUserId] = useState("");
  const [resetUserId, setResetUserId] = useState<string | null>(null);
  const [resetPasswordVal, setResetPasswordVal] = useState("");
  const [oneTimeResetUrl, setOneTimeResetUrl] = useState<string | null>(null);
  const [adminStatusMsg, setAdminStatusMsg] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [userSearchInput, setUserSearchInput] = useState("");
  const [appliedUserSearch, setAppliedUserSearch] = useState("");

  const isAdmin = user?.role === "admin";

  const usersQuery = useQuery({
    queryKey: ["admin-users"],
    queryFn: () => apiRequest<Paginated<UserSummary>>("/admin/users?limit=100"),
    enabled: isAdmin,
  });

  const projectsQuery = useQuery({
    queryKey: ["admin-projects"],
    queryFn: () => apiRequest<Paginated<ProjectItem>>("/projects?limit=100"),
    enabled: isAdmin,
  });

  const usageQuery = useQuery({
    queryKey: ["admin-usage"],
    queryFn: () => apiRequest<UsageSummary>("/admin/usage"),
    enabled: isAdmin,
  });

  const auditQuery = useQuery({
    queryKey: ["admin-audit"],
    queryFn: () => apiRequest<Paginated<AuditEntry>>("/admin/audit-logs?limit=50"),
    enabled: isAdmin,
  });

  const membersQuery = useQuery({
    queryKey: ["project-members", selectedProjectId],
    queryFn: () =>
      apiRequest<Array<{ user_id: string; email: string; full_name: string; role: string }>>(
        `/admin/projects/${selectedProjectId}/members`
      ),
    enabled: isAdmin && Boolean(selectedProjectId),
  });

  const filteredUsers = useMemo(() => {
    const allUsers = usersQuery.data?.items || [];
    const q = appliedUserSearch.trim().toLowerCase();
    if (!q) return allUsers;
    return allUsers.filter((u) => `${u.full_name} ${u.email} ${u.role}`.toLowerCase().includes(q));
  }, [usersQuery.data, appliedUserSearch]);

  const createUserMutation = useMutation({
    mutationFn: () =>
      apiRequest<UserSummary>("/admin/users", {
        method: "POST",
        body: JSON.stringify({
          email: newEmail.trim(),
          full_name: newName.trim(),
          password: newPassword,
          role: newRole,
        }),
      }),
    onSuccess: async () => {
      setNewEmail("");
      setNewName("");
      setNewPassword("");
      setFormError(null);
      await queryClient.invalidateQueries({ queryKey: ["admin-users"] });
    },
    onError: (err) => {
      setFormError(err instanceof ApiProblemError ? err.detail : "Failed to create user.");
    },
  });

  const toggleUserActiveMutation = useMutation({
    mutationFn: ({ userId, isActive }: { userId: string; isActive: boolean }) =>
      apiRequest<UserSummary>(`/admin/users/${userId}`, {
        method: "PATCH",
        body: JSON.stringify({ is_active: isActive }),
      }),
    onSuccess: async (updated) => {
      setFormError(null);
      setAdminStatusMsg(`${updated.email} ${updated.is_active ? "reactivated" : "deactivated"}.`);
      await queryClient.invalidateQueries({ queryKey: ["admin-users"] });
    },
    onError: (err) => {
      setAdminStatusMsg(null);
      setFormError(err instanceof ApiProblemError ? err.detail : "Failed to update user.");
    },
  });

  const resetUserPasswordMutation = useMutation({
    mutationFn: ({ userId, newPassword }: { userId: string; newPassword: string }) =>
      apiRequest<void>(`/admin/users/${userId}/reset-password`, {
        method: "POST",
        body: JSON.stringify({ new_password: newPassword }),
      }),
    onSuccess: () => {
      setFormError(null);
      setResetUserId(null);
      setResetPasswordVal("");
      setAdminStatusMsg("Password reset and active sessions revoked.");
    },
    onError: (err) => {
      setAdminStatusMsg(null);
      setFormError(err instanceof ApiProblemError ? err.detail : "Failed to reset password.");
    },
  });

  const issueResetLinkMutation = useMutation({
    mutationFn: (userId: string) =>
      apiRequest<{
        user_id: string;
        emailed: boolean;
        expires_at: string;
        reset_url?: string | null;
      }>(`/admin/users/${userId}/reset-link`, {
        method: "POST",
        body: JSON.stringify({ send_email: true }),
      }),
    onSuccess: (res) => {
      setFormError(null);
      setOneTimeResetUrl(res.reset_url || null);
      setAdminStatusMsg(
        res.emailed
          ? "Password reset email sent."
          : "One-time password reset link generated (copy below)."
      );
    },
    onError: (err) => {
      setAdminStatusMsg(null);
      setOneTimeResetUrl(null);
      setFormError(err instanceof ApiProblemError ? err.detail : "Failed to create reset link.");
    },
  });

  const assignMutation = useMutation({
    mutationFn: () =>
      apiRequest(`/admin/projects/${selectedProjectId}/members`, {
        method: "POST",
        body: JSON.stringify({ user_id: selectedUserId }),
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["project-members", selectedProjectId] });
    },
  });

  const revokeMutation = useMutation({
    mutationFn: (uid: string) =>
      apiRequest(`/admin/projects/${selectedProjectId}/members/${uid}`, {
        method: "DELETE",
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["project-members", selectedProjectId] });
    },
  });

  return (
    <AppShell>
      {!isAdmin ? (
        <NoPermissionState
          title="Administrator access required"
          description="Only workspace administrators can manage users, project access mappings, audit logs, and AI usage."
        />
      ) : (
        <div className="space-y-6">
          <div>
            <h1 className="text-[24px] font-semibold text-text">Administration & Governance</h1>
            <p className="text-[13px] text-text-secondary">
              Manage team accounts, project access mapping, audit history, and LLM cost tracking.
            </p>
          </div>

          {/* Usage & Cost KPIs */}
          {usageQuery.data ? (
            <div className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-4">
                <Panel className="p-4">
                  <p className="text-[12px] text-text-muted">LLM Calls</p>
                  <p className="mt-1 text-[24px] font-semibold tabular-nums">
                    {usageQuery.data.total_calls}
                  </p>
                </Panel>
                <Panel className="p-4">
                  <p className="text-[12px] text-text-muted">Input / Output Tokens</p>
                  <p className="mt-1 text-[17px] font-semibold tabular-nums">
                    {usageQuery.data.total_input_tokens.toLocaleString()} /{" "}
                    {usageQuery.data.total_output_tokens.toLocaleString()}
                  </p>
                </Panel>
                <Panel className="p-4">
                  <p className="text-[12px] text-text-muted">Estimated Spend</p>
                  <p className="mt-1 text-[24px] font-semibold tabular-nums">
                    ${usageQuery.data.total_cost_usd.toFixed(4)}
                  </p>
                </Panel>
                <Panel className="p-4">
                  <p className="text-[12px] text-text-muted">Prompt Cache Hits</p>
                  <p className="mt-1 text-[24px] font-semibold tabular-nums">
                    {usageQuery.data.cache_hits}
                  </p>
                </Panel>
              </div>

              {usageQuery.data.by_project.length > 0 ||
              (usageQuery.data.by_provider && usageQuery.data.by_provider.length > 0) ? (
                <div className="grid gap-4 lg:grid-cols-2">
                  {usageQuery.data.by_project.length > 0 ? (
                    <Panel>
                      <PanelHeader
                        title="Spend & Call Volume by Project"
                        description="Direct model call volume and estimated spend per analyzed repository."
                      />
                      <div className="space-y-3 p-5">
                        {(() => {
                          const maxCalls = Math.max(
                            1,
                            ...usageQuery.data.by_project.map((item) => item.calls)
                          );
                          return usageQuery.data.by_project.map((proj) => {
                            const widthPct = Math.max(4, Math.round((proj.calls / maxCalls) * 100));
                            return (
                              <div
                                key={proj.project_id || proj.project_name}
                                className="space-y-1 text-[13px]"
                              >
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <span className="font-medium text-text">{proj.project_name}</span>
                                  <span className="text-[12px] tabular-nums text-text-secondary">
                                    {proj.calls} calls · ${proj.cost_usd.toFixed(4)}
                                  </span>
                                </div>
                                <div className="h-2.5 w-full overflow-hidden rounded-full bg-surface-subtle">
                                  <div
                                    className="h-full rounded-full bg-accent transition-[width] duration-[var(--motion-slow)] ease-[var(--motion-ease)]"
                                    style={{ width: `${widthPct}%` }}
                                  />
                                </div>
                              </div>
                            );
                          });
                        })()}
                      </div>
                    </Panel>
                  ) : null}

                  {usageQuery.data.by_provider && usageQuery.data.by_provider.length > 0 ? (
                    <Panel>
                      <PanelHeader
                        title="Usage & Cost by Provider"
                        description="Token consumption and estimated spend grouped by provider and model."
                      />
                      <div className="space-y-3 p-5">
                        {usageQuery.data.by_provider.map((item) => (
                          <div
                            key={`${item.provider}-${item.model}`}
                            className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 pb-2.5 text-[13px] last:border-b-0 last:pb-0"
                          >
                            <div className="min-w-0">
                              <span className="font-medium text-text">{item.provider}</span>{" "}
                              <code className="font-mono text-[12px] text-text-secondary">
                                {item.model}
                              </code>
                            </div>
                            <span className="text-[12px] tabular-nums text-text-secondary">
                              {item.calls} calls ·{" "}
                              {(item.input_tokens + item.output_tokens).toLocaleString()} tok · $
                              {item.cost_usd.toFixed(4)}
                            </span>
                          </div>
                        ))}
                      </div>
                    </Panel>
                  ) : null}
                </div>
              ) : null}
            </div>
          ) : null}

          <LLMProviderSettings projects={projectsQuery.data?.items || []} />

          {/* User Management + Create */}
          <Panel>
            <PanelHeader
              title="Users & Roles"
              description="Create users and control active status."
            />
            <div className="space-y-4 p-4">
              <form
                autoComplete="off"
                onSubmit={(e) => {
                  e.preventDefault();
                  createUserMutation.mutate();
                }}
                className="grid gap-3 rounded-panel border border-border bg-surface-subtle/50 p-3 sm:grid-cols-5"
              >
                <input
                  type="email"
                  name="sw_new_user_email"
                  autoComplete="off"
                  required
                  value={newEmail}
                  onChange={(e) => setNewEmail(e.target.value)}
                  placeholder="email@company.com"
                  aria-label="New user email"
                  className="h-10 rounded-control border border-border bg-surface px-2.5 text-[14px]"
                />
                <input
                  type="text"
                  name="sw_new_user_full_name"
                  autoComplete="off"
                  required
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  placeholder="Full name"
                  aria-label="New user full name"
                  className="h-10 rounded-control border border-border bg-surface px-2.5 text-[14px]"
                />
                <input
                  type="password"
                  name="sw_new_user_password"
                  autoComplete="new-password"
                  required
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  placeholder="Temp password (10+ chars)"
                  aria-label="New user password"
                  className="h-10 rounded-control border border-border bg-surface px-2.5 text-[14px]"
                />
                <SelectMenu
                  ariaLabel="New user role"
                  value={newRole}
                  onChange={(v) => setNewRole(v as "member" | "viewer" | "admin")}
                  options={[
                    { value: "member", label: "Member" },
                    { value: "viewer", label: "Viewer" },
                    { value: "admin", label: "Admin" },
                  ]}
                />
                <Button type="submit" variant="primary" disabled={createUserMutation.isPending}>
                  {createUserMutation.isPending ? "Adding..." : "Create User"}
                </Button>
              </form>

              {formError ? (
                <p role="alert" className="text-[13px] text-danger">
                  {formError}
                </p>
              ) : null}
              {adminStatusMsg ? (
                <div
                  role="status"
                  className="space-y-2 rounded-control border border-success/30 bg-success-bg/60 p-3 text-[13px] text-success"
                >
                  <p>{adminStatusMsg}</p>
                  {oneTimeResetUrl ? (
                    <div className="flex flex-wrap items-center gap-2">
                      <code className="break-all rounded bg-surface px-2 py-1 font-mono text-[12px] text-text">
                        {oneTimeResetUrl}
                      </code>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => void navigator.clipboard?.writeText(oneTimeResetUrl)}
                      >
                        Copy link
                      </Button>
                    </div>
                  ) : null}
                </div>
              ) : null}

              {usersQuery.isLoading ? (
                <LoadingSkeleton rows={3} />
              ) : usersQuery.error ? (
                <ErrorState
                  detail={
                    usersQuery.error instanceof ApiProblemError
                      ? usersQuery.error.detail
                      : "Failed to load users."
                  }
                  requestId={
                    usersQuery.error instanceof ApiProblemError ? usersQuery.error.requestId : null
                  }
                />
              ) : (
                <div className="space-y-3">
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      setAppliedUserSearch(userSearchInput);
                    }}
                    className="flex flex-wrap items-center gap-2"
                  >
                    <div className="relative flex-1 min-w-[220px] max-w-sm">
                      <Search
                        className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-text-muted"
                        strokeWidth={1.75}
                      />
                      <input
                        type="search"
                        value={userSearchInput}
                        onChange={(e) => {
                          const val = e.target.value;
                          setUserSearchInput(val);
                          if (!val.trim()) setAppliedUserSearch("");
                        }}
                        placeholder="Search by name, email, or role..."
                        aria-label="Search users"
                        className="min-h-[40px] w-full rounded-control border border-border bg-surface pl-8 pr-3 text-[14px] text-text placeholder:text-text-muted"
                      />
                    </div>
                    <Button type="submit" variant="secondary">
                      <Search className="h-4 w-4" strokeWidth={1.75} />
                      Search
                    </Button>
                    {appliedUserSearch ? (
                      <Button
                        type="button"
                        variant="ghost"
                        onClick={() => {
                          setUserSearchInput("");
                          setAppliedUserSearch("");
                        }}
                      >
                        Clear
                      </Button>
                    ) : null}
                  </form>

                  <DataTable
                    rows={filteredUsers}
                    rowKey={(u) => u.id}
                    pageSize={10}
                    columns={[
                      {
                        key: "name",
                        header: "User",
                        sortValue: (u) => u.full_name,
                        render: (u) => (
                          <div>
                            <p className="font-medium text-text">{u.full_name}</p>
                            <p className="text-[12px] text-text-muted">{u.email}</p>
                          </div>
                        ),
                      },
                      {
                        key: "role",
                        header: "Role",
                        sortValue: (u) => u.role,
                        render: (u) => <Badge tone="neutral">{u.role}</Badge>,
                      },
                      {
                        key: "status",
                        header: "Status",
                        render: (u) => (
                          <StatusBadge status={u.is_active ? "active" : "deactivated"} />
                        ),
                      },
                      {
                        key: "last_login",
                        header: "Last Login",
                        render: (u) => (
                          <span className="text-[12px] text-text-secondary">
                            {formatRelativeTime(u.last_login_at)}
                          </span>
                        ),
                      },
                      {
                        key: "actions",
                        header: "Actions",
                        render: (u) => {
                          const isDemo = u.email.toLowerCase() === "demo.pm@sourcewise.dev";
                          return (
                            <div className="flex flex-wrap items-center gap-1.5 opacity-100 transition-opacity duration-[var(--motion-fast)] lg:opacity-75 lg:group-hover:opacity-100 lg:group-focus-within:opacity-100">
                              <Button
                                size="sm"
                                variant={u.is_active ? "danger" : "secondary"}
                                disabled={
                                  u.id === user?.id || isDemo || toggleUserActiveMutation.isPending
                                }
                                onClick={() =>
                                  toggleUserActiveMutation.mutate({
                                    userId: u.id,
                                    isActive: !u.is_active,
                                  })
                                }
                              >
                                {u.is_active ? "Deactivate" : "Activate"}
                              </Button>
                              {isDemo ? (
                                <Badge tone="neutral">Demo locked</Badge>
                              ) : resetUserId === u.id ? (
                                <form
                                  onSubmit={(e) => {
                                    e.preventDefault();
                                    resetUserPasswordMutation.mutate({
                                      userId: u.id,
                                      newPassword: resetPasswordVal,
                                    });
                                  }}
                                  className="flex items-center gap-1"
                                >
                                  <input
                                    type="password"
                                    name="sw_reset_user_password"
                                    autoComplete="new-password"
                                    required
                                    value={resetPasswordVal}
                                    onChange={(e) => setResetPasswordVal(e.target.value)}
                                    placeholder="New password"
                                    aria-label={`New password for ${u.email}`}
                                    className="h-8 w-32 rounded-control border border-border bg-surface px-2 text-[12px]"
                                  />
                                  <Button
                                    type="submit"
                                    size="sm"
                                    variant="primary"
                                    disabled={resetUserPasswordMutation.isPending}
                                  >
                                    Save
                                  </Button>
                                  <Button
                                    size="sm"
                                    variant="ghost"
                                    onClick={() => {
                                      setResetUserId(null);
                                      setResetPasswordVal("");
                                    }}
                                  >
                                    Cancel
                                  </Button>
                                </form>
                              ) : (
                                <>
                                  <Button
                                    size="sm"
                                    variant="secondary"
                                    disabled={!u.is_active || issueResetLinkMutation.isPending}
                                    onClick={() => issueResetLinkMutation.mutate(u.id)}
                                  >
                                    Send reset link
                                  </Button>
                                  <Button
                                    size="sm"
                                    variant="ghost"
                                    onClick={() => {
                                      setResetUserId(u.id);
                                      setResetPasswordVal("");
                                    }}
                                  >
                                    Set password
                                  </Button>
                                </>
                              )}
                            </div>
                          );
                        },
                      },
                    ]}
                  />
                </div>
              )}
            </div>
          </Panel>

          {/* User-to-Project Access Mapping */}
          <Panel>
            <PanelHeader
              title="Project Access Mapping"
              description="Assign specific Members/Viewers to specific projects (server-enforced isolation)."
            />
            <div className="space-y-3 p-4">
              <div className="flex flex-wrap items-center gap-3">
                <SelectMenu
                  ariaLabel="Select project to map access"
                  value={selectedProjectId}
                  onChange={setSelectedProjectId}
                  placeholder="Select a project..."
                  searchable
                  searchPlaceholder="Search projects..."
                  className="w-[240px]"
                  options={[
                    { value: "", label: "Select a project..." },
                    ...(projectsQuery.data?.items || []).map((p) => ({
                      value: p.id,
                      label: p.name,
                    })),
                  ]}
                />

                {selectedProjectId ? (
                  <>
                    <SelectMenu
                      ariaLabel="Select user to grant access"
                      value={selectedUserId}
                      onChange={setSelectedUserId}
                      placeholder="Select user to assign..."
                      searchable
                      searchPlaceholder="Search users..."
                      className="w-[280px]"
                      options={[
                        { value: "", label: "Select user to assign..." },
                        ...(usersQuery.data?.items || []).map((u) => ({
                          value: u.id,
                          label: u.full_name,
                          hint: u.email,
                        })),
                      ]}
                    />
                    <Button
                      variant="primary"
                      size="sm"
                      disabled={!selectedUserId || assignMutation.isPending}
                      onClick={() => assignMutation.mutate()}
                    >
                      Grant Access
                    </Button>
                  </>
                ) : null}
              </div>

              {selectedProjectId && membersQuery.data ? (
                <div className="divide-y divide-border rounded-panel border border-border">
                  {membersQuery.data.length === 0 ? (
                    <p className="p-3 text-[13px] text-text-muted">
                      No non-admin members assigned yet.
                    </p>
                  ) : (
                    membersQuery.data.map((m) => (
                      <div
                        key={m.user_id}
                        className="flex items-center justify-between px-3 py-2 text-[13px]"
                      >
                        <span>
                          <strong>{m.full_name}</strong> ({m.email}) · <Badge>{m.role}</Badge>
                        </span>
                        <Button
                          size="sm"
                          variant="danger"
                          onClick={() => revokeMutation.mutate(m.user_id)}
                        >
                          Revoke
                        </Button>
                      </div>
                    ))
                  )}
                </div>
              ) : null}
            </div>
          </Panel>

          {/* Audit Log */}
          <Panel>
            <PanelHeader title="Security & Functional Audit Log" />
            <div className="p-4">
              {auditQuery.isLoading ? (
                <LoadingSkeleton rows={3} />
              ) : (
                <DataTable
                  rows={auditQuery.data?.items || []}
                  rowKey={(a) => a.id}
                  columns={[
                    {
                      key: "action",
                      header: "Action",
                      sortValue: (a) => a.action,
                      render: (a) => <span className="font-mono text-[12px]">{a.action}</span>,
                    },
                    {
                      key: "target",
                      header: "Target",
                      render: (a) => (
                        <span className="text-[12px] text-text-secondary">
                          {a.target_type} {a.target_id ? `(${a.target_id.slice(0, 8)})` : ""}
                        </span>
                      ),
                    },
                    {
                      key: "when",
                      header: "Time",
                      render: (a) => (
                        <span className="text-[12px] text-text-muted">
                          {formatRelativeTime(a.created_at)}
                        </span>
                      ),
                    },
                  ]}
                />
              )}
            </div>
          </Panel>
        </div>
      )}
    </AppShell>
  );
}
