"use client";

import React, { useState } from "react";
import Link from "next/link";
import { AlertCircle, ArrowLeft, CheckCircle2, Mail } from "lucide-react";
import { ApiProblemError, apiRequest } from "@/lib/api-client";
import { Button } from "@/components/ui/Button";
import { Panel } from "@/components/ui/Card";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [submittedMsg, setSubmittedMsg] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!email.trim()) {
      setErrorMsg("Enter your work email address.");
      return;
    }
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const res = await apiRequest<{ message: string }>("/auth/forgot-password", {
        method: "POST",
        body: JSON.stringify({ email: email.trim() }),
      });
      setSubmittedMsg(res.message);
    } catch (err) {
      if (err instanceof ApiProblemError) {
        setErrorMsg(err.detail);
      } else {
        setErrorMsg("Unable to send reset request. Check that the API service is reachable.");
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
            <Mail className="h-[18px] w-[18px]" strokeWidth={1.75} />
          </div>
          <div>
            <h1 className="text-[24px] font-semibold leading-8 text-text">Reset your password</h1>
            <p className="text-[13px] text-text-secondary">
              Enter your email address and we will send a one-time reset link.
            </p>
          </div>
        </div>

        <Panel className="p-6 shadow-elev-2">
          {submittedMsg ? (
            <div className="space-y-4">
              <div
                role="status"
                className="flex items-start gap-2.5 rounded-control border border-success/30 bg-success-bg p-3.5 text-[13px] text-success"
              >
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} />
                <span>{submittedMsg}</span>
              </div>
              <p className="text-[13px] text-text-secondary">
                The reset link expires in 30 minutes. Check your spam folder if it does not arrive
                within a few minutes, or contact an administrator if email delivery is not enabled.
              </p>
              <div className="flex flex-wrap items-center gap-3 pt-1">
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
              {errorMsg ? (
                <div
                  role="alert"
                  className="flex items-start gap-2 rounded-control border border-danger/30 bg-danger-bg p-3 text-[13px] text-danger"
                >
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} />
                  <span>{errorMsg}</span>
                </div>
              ) : null}

              <div className="space-y-1.5">
                <label htmlFor="forgot-email" className="block text-[13px] font-medium text-text">
                  Work email
                </label>
                <input
                  id="forgot-email"
                  type="email"
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="pm@company.com"
                  className="min-h-[44px] w-full rounded-control border border-border bg-surface px-3 text-[16px] text-text placeholder:text-text-muted sm:text-[14px]"
                />
              </div>

              <Button
                type="submit"
                variant="primary"
                loading={submitting}
                disabled={submitting}
                className="w-full"
              >
                {submitting ? "Sending link..." : "Send reset link"}
              </Button>

              <div className="pt-1">
                <Link
                  href="/login"
                  className="inline-flex min-h-[44px] items-center gap-1.5 text-[13px] font-medium text-accent hover:underline"
                >
                  <ArrowLeft className="h-4 w-4" strokeWidth={1.75} />
                  Back to sign in
                </Link>
              </div>
            </form>
          )}
        </Panel>
      </div>
    </main>
  );
}
