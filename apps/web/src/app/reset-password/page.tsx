"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertCircle, ArrowLeft, KeyRound } from "lucide-react";
import { ApiProblemError, apiRequest } from "@/lib/api-client";
import { evaluatePasswordRules, PasswordChecklist } from "@/components/auth/PasswordChecklist";
import { Button } from "@/components/ui/Button";
import { Panel } from "@/components/ui/Card";
import { LoadingSkeleton } from "@/components/ui/StatePanels";

export default function ResetPasswordPage() {
  const router = useRouter();
  const [token, setToken] = useState<string>("");
  const [checking, setChecking] = useState(true);
  const [tokenValid, setTokenValid] = useState(false);
  const [invalidReason, setInvalidReason] = useState<string>(
    "This password reset link is missing, invalid, or expired."
  );

  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const urlToken = params.get("token") || "";
    if (urlToken) {
      window.history.replaceState({}, "", "/reset-password");
    }
    setToken(urlToken);

    if (!urlToken || urlToken.length < 16) {
      setTokenValid(false);
      setChecking(false);
      return;
    }

    let mounted = true;
    void apiRequest<{ valid: boolean; message: string }>("/auth/reset-password/validate", {
      method: "POST",
      body: JSON.stringify({ token: urlToken }),
    })
      .then((res) => {
        if (!mounted) return;
        setTokenValid(res.valid);
        if (!res.valid && res.message) setInvalidReason(res.message);
      })
      .catch((err) => {
        if (!mounted) return;
        setTokenValid(false);
        if (err instanceof ApiProblemError) setInvalidReason(err.detail);
      })
      .finally(() => {
        if (mounted) setChecking(false);
      });

    return () => {
      mounted = false;
    };
  }, []);

  const policy = evaluatePasswordRules(newPassword, null, confirmPassword);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!policy.allMet) {
      setSubmitError("Complete all password requirements before saving.");
      return;
    }
    setSubmitting(true);
    setSubmitError(null);
    try {
      await apiRequest<{ message: string }>("/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({ token, new_password: newPassword }),
      });
      router.replace("/login?reset=success");
    } catch (err) {
      if (err instanceof ApiProblemError) {
        setSubmitError(err.detail);
      } else {
        setSubmitError("Unable to update password. Request a new reset link and try again.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="flex min-h-[100dvh] items-center justify-center bg-bg px-4 py-10 sm:px-6">
      <div className="w-full max-w-md space-y-5">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-panel border border-border bg-surface text-accent shadow-elev-1">
            <KeyRound className="h-[18px] w-[18px]" strokeWidth={1.75} />
          </div>
          <div>
            <h1 className="text-[24px] font-semibold leading-8 text-text">Choose a new password</h1>
            <p className="text-[13px] text-text-secondary">
              Set a strong password to finish recovering access to your account.
            </p>
          </div>
        </div>

        <Panel className="p-6 shadow-elev-2">
          {checking ? (
            <LoadingSkeleton rows={2} />
          ) : !tokenValid ? (
            <div className="space-y-4">
              <div
                role="alert"
                className="flex items-start gap-2.5 rounded-control border border-danger/30 bg-danger-bg p-3.5 text-[13px] text-danger"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} />
                <span>{invalidReason}</span>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <Link
                  href="/forgot-password"
                  className="inline-flex min-h-[44px] items-center justify-center rounded-control bg-accent-solid px-4 text-[14px] font-medium text-white shadow-elev-1 hover:bg-accent-solid-hover"
                >
                  Request a new reset link
                </Link>
                <Link
                  href="/login"
                  className="inline-flex min-h-[44px] items-center gap-1.5 text-[13px] font-medium text-accent hover:underline"
                >
                  <ArrowLeft className="h-4 w-4" strokeWidth={1.75} />
                  Back to sign in
                </Link>
              </div>
            </div>
          ) : (
            <form onSubmit={handleSubmit} className="space-y-4" noValidate>
              {submitError ? (
                <div
                  role="alert"
                  className="flex items-start gap-2 rounded-control border border-danger/30 bg-danger-bg p-3 text-[13px] text-danger"
                >
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} />
                  <span>{submitError}</span>
                </div>
              ) : null}

              <div className="space-y-1.5">
                <label htmlFor="reset-new-pw" className="block text-[13px] font-medium text-text">
                  New password
                </label>
                <input
                  id="reset-new-pw"
                  type="password"
                  autoComplete="new-password"
                  required
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="min-h-[44px] w-full rounded-control border border-border bg-surface px-3 text-[16px] text-text sm:text-[14px]"
                />
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor="reset-confirm-pw"
                  className="block text-[13px] font-medium text-text"
                >
                  Confirm new password
                </label>
                <input
                  id="reset-confirm-pw"
                  type="password"
                  autoComplete="new-password"
                  required
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  className="min-h-[44px] w-full rounded-control border border-border bg-surface px-3 text-[16px] text-text sm:text-[14px]"
                />
              </div>

              <PasswordChecklist password={newPassword} confirmPassword={confirmPassword} />

              <Button
                type="submit"
                variant="primary"
                loading={submitting}
                disabled={submitting || !policy.allMet}
                className="w-full"
              >
                {submitting ? "Updating password..." : "Update password"}
              </Button>
            </form>
          )}
        </Panel>
      </div>
    </main>
  );
}
