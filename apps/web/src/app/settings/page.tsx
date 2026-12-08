"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery } from "@tanstack/react-query";
import { ApiProblemError, apiRequest } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import { formatRelativeTime } from "@/lib/utils";
import { AppShell } from "@/components/shell/AppShell";
import { evaluatePasswordRules, PasswordChecklist } from "@/components/auth/PasswordChecklist";
import { Button } from "@/components/ui/Button";
import { Panel, PanelHeader } from "@/components/ui/Card";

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

  return (
    <AppShell>
      <div className="space-y-6">
        <div>
          <h1 className="text-[24px] font-semibold text-text">Account Settings & Sessions</h1>
          <p className="text-[13px] text-text-secondary">
            {user?.full_name} ({user?.email}) · Role: {user?.role}
          </p>
        </div>

        <div className="grid gap-6 lg:grid-cols-2">
          <Panel>
            <PanelHeader title="Change Password" />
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
                  <label htmlFor="cur-pw" className="block text-[13px] font-medium">
                    Current password
                  </label>
                  <input
                    id="cur-pw"
                    type="password"
                    value={currentPassword}
                    onChange={(e) => setCurrentPassword(e.target.value)}
                    className="min-h-[44px] w-full rounded-control border border-border bg-surface px-3 text-[16px] sm:text-[13px]"
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="new-pw" className="block text-[13px] font-medium">
                    New password
                  </label>
                  <input
                    id="new-pw"
                    type="password"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    className="min-h-[44px] w-full rounded-control border border-border bg-surface px-3 text-[16px] sm:text-[13px]"
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="confirm-pw" className="block text-[13px] font-medium">
                    Confirm new password
                  </label>
                  <input
                    id="confirm-pw"
                    type="password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    className="min-h-[44px] w-full rounded-control border border-border bg-surface px-3 text-[16px] sm:text-[13px]"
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
