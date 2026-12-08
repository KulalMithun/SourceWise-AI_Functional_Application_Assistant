"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertCircle, CheckCircle2, Lock } from "lucide-react";
import { ApiProblemError, apiRequest, type UserSummary } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import { ShikiCodeViewer } from "@/components/evidence/ShikiCodeViewer";
import { Badge, ConfidenceBadge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Panel } from "@/components/ui/Card";

const PREVIEW_CODE = [
  "def approve_sales_order(order, actor):",
  "    if actor.role not in {'sales_manager', 'finance_admin'}:",
  "        raise PermissionError('Manager approval required')",
  "    if order.total_amount > Decimal('5000.00') and not order.credit_cleared:",
  "        raise ValidationError('Credit review required above $5,000')",
  "    order.status = 'approved'",
  "    reserve_inventory(order.line_items)",
  "    return order",
].join("\n");

export default function LoginPage() {
  const router = useRouter();
  const { setUser } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [resetSuccess, setResetSuccess] = useState(false);

  useEffect(() => {
    if (new URLSearchParams(window.location.search).get("reset") === "success") {
      setResetSuccess(true);
    }
  }, []);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!email.trim() || !password) {
      setErrorMsg("Enter both your email address and password.");
      return;
    }
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const res = await apiRequest<{ user: UserSummary; csrf_token: string }>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email: email.trim(), password }),
      });
      setUser(res.user);
      router.replace("/projects");
    } catch (err) {
      if (err instanceof ApiProblemError) {
        setErrorMsg(err.detail);
      } else {
        setErrorMsg("Unable to sign in. Check that the API service is reachable.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="flex min-h-[100dvh] items-center justify-center bg-bg px-4 py-10 sm:px-6">
      <div className="grid w-full max-w-5xl items-center gap-8 lg:grid-cols-12">
        <div className="mx-auto w-full max-w-md space-y-5 lg:col-span-5 lg:mx-0">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-panel border border-border bg-surface text-accent shadow-elev-1">
              <Lock className="h-[18px] w-[18px]" strokeWidth={1.75} />
            </div>
            <div>
              <h1 className="text-[24px] font-semibold leading-8 text-text">
                Sign in to SourceWise
              </h1>
              <p className="text-[13px] text-text-secondary">
                Functional Application Expert for Project Managers and Business Analysts
              </p>
            </div>
          </div>

          <Panel className="p-6 shadow-elev-2">
            <form onSubmit={handleSubmit} className="space-y-4" noValidate>
              {resetSuccess ? (
                <div
                  role="status"
                  className="flex items-start gap-2 rounded-control border border-success/30 bg-success-bg p-3 text-[13px] text-success"
                >
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} />
                  <span>Password updated. Sign in with your new password.</span>
                </div>
              ) : null}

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
                <label htmlFor="login-email" className="block text-[13px] font-medium text-text">
                  Work email
                </label>
                <input
                  id="login-email"
                  type="email"
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="pm@company.com"
                  className="min-h-[44px] w-full rounded-control border border-border bg-surface px-3 text-[16px] text-text placeholder:text-text-muted sm:text-[14px]"
                />
              </div>

              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <label
                    htmlFor="login-password"
                    className="block text-[13px] font-medium text-text"
                  >
                    Password
                  </label>
                  <Link
                    href="/forgot-password"
                    className="inline-flex min-h-[32px] items-center text-[12px] font-medium text-accent hover:underline"
                  >
                    Forgot password?
                  </Link>
                </div>
                <input
                  id="login-password"
                  type="password"
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="min-h-[44px] w-full rounded-control border border-border bg-surface px-3 text-[16px] text-text sm:text-[14px]"
                />
              </div>

              <Button
                type="submit"
                variant="primary"
                loading={submitting}
                disabled={submitting}
                className="w-full"
              >
                {submitting ? "Signing in..." : "Sign in"}
              </Button>
            </form>
          </Panel>

          <Panel className="bg-surface-subtle/70 p-4 text-[12px] text-text-secondary">
            <p className="font-semibold text-text">Seeded read-only demo account</p>
            <p className="mt-1">
              Email: <code className="font-mono text-text">demo.pm@sourcewise.dev</code> · Password:{" "}
              <code className="font-mono text-text">DemoReadOnly1!</code>
            </p>
            <p className="mt-1 text-text-muted">
              Demo viewer has read-only access to the seeded Northstar ERP repository.
            </p>
          </Panel>
        </div>

        <aside
          aria-label="Evidence-backed workspace preview"
          className="hidden lg:col-span-7 lg:block"
        >
          <Panel className="space-y-4 p-6 shadow-elev-2">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
              <div className="flex items-center gap-2">
                <ConfidenceBadge confidence="high" />
                <Badge tone="neutral">commit a4f8c19</Badge>
              </div>
              <span className="inline-flex items-center gap-1.5 text-[12px] font-medium text-success">
                <CheckCircle2 className="h-4 w-4" strokeWidth={1.75} />
                Verified at pinned commit
              </span>
            </div>

            <div className="space-y-2">
              <p className="text-[12px] font-semibold uppercase tracking-wide text-text-muted">
                Example Functional Answer
              </p>
              <p className="text-[15px] font-medium leading-6 text-text">
                Orders above $5,000 require credit clearance and manager role permission before
                inventory reservation runs.
              </p>
              <p className="text-[13px] text-text-secondary">
                Every claim links directly to verified source symbols and exact line ranges.
              </p>
            </div>

            <div className="h-[230px]">
              <ShikiCodeViewer
                filePath="sales/approval_service.py"
                language="python"
                content={PREVIEW_CODE}
                highlightStart={2}
                highlightEnd={7}
              />
            </div>
          </Panel>
        </aside>
      </div>
    </main>
  );
}
