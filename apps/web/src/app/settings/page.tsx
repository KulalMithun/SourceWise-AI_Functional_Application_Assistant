"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery } from "@tanstack/react-query";
import { FolderKanban, KeyRound, Layers, ShieldCheck, UserCheck } from "lucide-react";
import { ApiProblemError, apiRequest, type Paginated, type ProjectItem } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import { formatRelativeTime } from "@/lib/utils";
import { AppShell } from "@/components/shell/AppShell";
import { evaluatePasswordRules, PasswordChecklist } from "@/components/auth/PasswordChecklist";
import { Badge, StatusBadge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Panel, PanelHeader } from "@/components/ui/Card";
import { CountUpNumber } from "@/components/ui/CountUpNumber";

interface SessionItem {
  id: string;
  created_at: string;
  expires_at: string;
  user_agent?: string | null;
  ip_address?: string | null;
}

export default function SettingsPage() {
  const { user, setUser } = useAuth();
  const router = useRouter();
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [pwMessage, setPwMessage] = useState<string | null>(null);
  const [pwError, setPwError] = useState<string | null>(null);

  const policy = evaluatePasswordRules(newPassword, user?.email, confirmPassword);
  const passwordBlocked = user?.role === "viewer" || user?.email === "demo.pm@sourcewise.dev";

  const sessionsQuery = useQuery({
    queryKey: ["my-sessions"],
    queryFn: () => apiRequest<SessionItem[]>("/auth/sessions"),
  });

  const projectsQuery = useQuery({
    queryKey: ["settings-projects-stats"],
    queryFn: () => apiRequest<Paginated<ProjectItem>>("/projects?limit=100"),
    enabled: Boolean(user),
  });

  const changePwMutation = useMutation({
    mutationFn: () =>
      apiRequest<void>("/auth/change-password", {
        method: "POST",
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
      }),
    onSuccess: () => {
      setPwMessage("Password updated and other active sessions signed out.");
      setPwError(null);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
    },
    onError: (err) => {
      setPwMessage(null);
      setPwError(err instanceof ApiProblemError ? err.detail : "Failed to update password.");
    },
  });

  const logoutAllMutation = useMutation({
    mutationFn: () => apiRequest<void>("/auth/logout-all", { method: "POST" }),
    onSuccess: () => {
      setUser(null);
      router.replace("/login");
    },
  });

  const projects = projectsQuery.data?.items || [];
  const readyCount = projects.filter((p) => p.status === "ready").length;
  const totalModules = projects.reduce((sum, p) => sum + (p.module_count || 0), 0);
  const totalRules = projects.reduce((sum, p) => sum + (p.rule_count || 0), 0);
  const activeSessionsCount = (sessionsQuery.data || []).length;
  const initials =
    (user?.full_name || "U")
      .split(/\s+/)
      .slice(0, 2)
      .map((part) => part[0] || "")
      .join("") || "U";

  return (
    <AppShell>
      <div className="space-y-6">
        <div>
          <h1 className="text-[24px] font-semibold text-text">Profile, Stats & Security</h1>
          <p className="text-[13px] text-text-secondary">
            Review your account details, accessible repository metrics, password policy, and active
            sessions.
          </p>
        </div>

        {/* Profile & Stats */}
        <div className="grid gap-4 lg:grid-cols-12">
          <Panel className="p-5 lg:col-span-5">
            <div className="flex items-start gap-3.5">
              <span
                className="inline-flex h-12 w-12 shrink-0 items-center justify-center rounded-full border border-border bg-accent-wash text-[15px] font-semibold uppercase text-accent"
                aria-hidden="true"
              >
                {initials}
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="truncate text-[17px] font-semibold text-text">
                    {user?.full_name || "User"}
                  </h2>
                  <Badge tone="accent">{user?.role || "member"}</Badge>
                  <StatusBadge status={user?.is_active ? "active" : "deactivated"} />
                </div>
                <p className="mt-0.5 truncate text-[13px] text-text-secondary">{user?.email}</p>
              </div>
            </div>

            <dl className="mt-4 grid grid-cols-2 gap-3 border-t border-border pt-4 text-[13px]">
              <div>
                <dt className="text-[12px] text-text-muted">Member since</dt>
                <dd className="mt-0.5 font-medium text-text">
                  {user?.created_at ? formatRelativeTime(user.created_at) : "unknown"}
                </dd>
              </div>
              <div>
                <dt className="text-[12px] text-text-muted">Last login</dt>
                <dd className="mt-0.5 font-medium text-text">
                  {user?.last_login_at ? formatRelativeTime(user.last_login_at) : "Current session"}
                </dd>
              </div>
            </dl>
          </Panel>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:col-span-7">
            {[
              { label: "Projects", value: projects.length, icon: FolderKanban },
              { label: "Ready Briefs", value: readyCount, icon: ShieldCheck },
              {
                label: "Modules / Rules",
                value: `${totalModules} / ${totalRules}`,
                isText: true,
                icon: Layers,
              },
              { label: "Active Sessions", value: activeSessionsCount, icon: UserCheck },
            ].map((stat) => {
              const Icon = stat.icon;
              return (
                <Panel key={stat.label} className="flex flex-col justify-between p-4">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-[12px] font-medium text-text-muted">{stat.label}</p>
                    <span className="flex h-8 w-8 items-center justify-center rounded-control border border-border bg-accent-wash/60 text-accent">
                      <Icon className="h-4 w-4" strokeWidth={1.75} />
                    </span>
                  </div>
                  <p className="mt-3 text-[22px] font-semibold leading-7 tabular-nums text-text">
                    {"isText" in stat && stat.isText ? (
                      stat.value
                    ) : (
                      <CountUpNumber value={Number(stat.value)} />
                    )}
                  </p>
                </Panel>
              );
            })}
          </div>
        </div>

        <div className="grid gap-6 lg:grid-cols-2">
          <Panel>
            <PanelHeader
              title="Change Password"
              actions={<KeyRound className="h-4 w-4 text-text-muted" strokeWidth={1.75} />}
            />
            {passwordBlocked ? (
              <div className="p-5 text-[13px] text-text-secondary">
                Password updates are disabled for the seeded read-only demo account.
              </div>
            ) : (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  if (!policy.allMet) {
                    setPwError("Complete all password requirements before updating.");
                    return;
                  }
                  changePwMutation.mutate();
                }}
                className="space-y-3 p-5"
              >
                {pwError ? (
                  <p role="alert" className="text-[13px] text-danger">
                    {pwError}
                  </p>
                ) : null}
                {pwMessage ? (
                  <p role="status" className="text-[13px] text-success">
                    {pwMessage}
                  </p>
                ) : null}
                <div className="space-y-1">
                  <label htmlFor="cur-pw" className="block text-[14px] font-medium text-text">
                    Current password
                  </label>
                  <input
                    id="cur-pw"
                    type="password"
                    autoComplete="current-password"
                    value={currentPassword}
                    onChange={(e) => setCurrentPassword(e.target.value)}
                    className="min-h-[44px] w-full rounded-control border border-border bg-surface px-3 text-[16px] sm:text-[14px]"
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="new-pw" className="block text-[14px] font-medium text-text">
                    New password
                  </label>
                  <input
                    id="new-pw"
                    type="password"
                    autoComplete="new-password"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    className="min-h-[44px] w-full rounded-control border border-border bg-surface px-3 text-[16px] sm:text-[14px]"
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="confirm-pw" className="block text-[14px] font-medium text-text">
                    Confirm new password
                  </label>
                  <input
                    id="confirm-pw"
                    type="password"
                    autoComplete="new-password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    className="min-h-[44px] w-full rounded-control border border-border bg-surface px-3 text-[16px] sm:text-[14px]"
                  />
                </div>
                <PasswordChecklist
                  password={newPassword}
                  confirmPassword={confirmPassword}
                  email={user?.email}
                />
                <Button
                  type="submit"
                  variant="primary"
                  loading={changePwMutation.isPending}
                  disabled={!policy.allMet || changePwMutation.isPending}
                >
                  Update password
                </Button>
              </form>
            )}
          </Panel>

          <Panel>
            <PanelHeader
              title="Active Sessions"
              description="Revoke every active refresh and access token across all devices."
              actions={
                <Button
                  variant="danger"
                  size="sm"
                  disabled={logoutAllMutation.isPending}
                  onClick={() => logoutAllMutation.mutate()}
                >
                  Sign out everywhere
                </Button>
              }
            />
            <div className="divide-y divide-border p-4">
              {(sessionsQuery.data || []).map((s) => (
                <div key={s.id} className="py-2 text-[12px] text-text-secondary">
                  <p className="font-mono text-text">Session {s.id.slice(0, 8)}</p>
                  <p>
                    Started {formatRelativeTime(s.created_at)} · IP {s.ip_address || "unknown"}
                  </p>
                </div>
              ))}
            </div>
          </Panel>
        </div>
      </div>
    </AppShell>
  );
}
