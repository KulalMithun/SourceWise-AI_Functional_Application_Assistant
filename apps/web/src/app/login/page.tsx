"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { AlertCircle, Lock } from "lucide-react";
import { ApiProblemError, apiRequest, type UserSummary } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import { Button } from "@/components/ui/Button";
import { Panel } from "@/components/ui/Card";

export default function LoginPage() {
  const router = useRouter();
  const { setUser } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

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
    <main className="flex min-h-screen items-center justify-center bg-bg px-4 py-12">
      <div className="w-full max-w-md space-y-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-control border border-border bg-surface text-accent">
            <Lock className="h-4 w-4" strokeWidth={1.5} />
          </div>
          <div>
            <h1 className="text-[20px] font-semibold leading-7 text-text">Sign in to SourceWise</h1>
            <p className="text-[13px] text-text-secondary">
              Functional Application Expert for Project Managers and Business Analysts
            </p>
          </div>
        </div>

        <Panel className="p-6">
          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            {errorMsg ? (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-control border border-danger/30 bg-danger-bg p-3 text-[13px] text-danger"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.5} />
                <span>{errorMsg}</span>
              </div>
            ) : null}

            <div className="space-y-1">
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
                className="h-9 w-full rounded-control border border-border bg-surface px-3 text-[14px] text-text placeholder:text-text-muted"
              />
            </div>

            <div className="space-y-1">
              <label htmlFor="login-password" className="block text-[13px] font-medium text-text">
                Password
              </label>
              <input
                id="login-password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="h-9 w-full rounded-control border border-border bg-surface px-3 text-[14px] text-text"
              />
            </div>

            <Button type="submit" variant="primary" disabled={submitting} className="w-full">
              {submitting ? "Signing in..." : "Sign in"}
            </Button>
          </form>
        </Panel>

        <Panel className="bg-surface-subtle/60 p-4 text-[12px] text-text-secondary">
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
    </main>
  );
}
