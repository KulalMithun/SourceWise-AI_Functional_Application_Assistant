"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertCircle, Check, CheckCircle2, Copy, Eye, EyeOff, Lock } from "lucide-react";
import { ApiProblemError, apiRequest, type UserSummary } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import { Button } from "@/components/ui/Button";
import { Panel } from "@/components/ui/Card";

const DEMO_ACCOUNTS = [
  {
    role: "Admin",
    email: "admin@sourcewise.dev",
    password: "AdminPassw0rd!",
  },
  {
    role: "Member A (Northstar ERP)",
    email: "usera@sourcewise.dev",
    password: "MemberAPass0rd!",
  },
  {
    role: "Member B (Billing Portal)",
    email: "userb@sourcewise.dev",
    password: "MemberBPass0rd!",
  },
  {
    role: "Read-Only Demo Viewer",
    email: "demo.pm@sourcewise.dev",
    password: "DemoReadOnly1!",
  },
] as const;

export default function LoginPage() {
  const router = useRouter();
  const { setUser } = useAuth();
  const formRef = useRef<HTMLFormElement | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [resetSuccess, setResetSuccess] = useState(false);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [demoConfig, setDemoConfig] = useState<{
    demo_mode: boolean;
    demo_email?: string | null;
    demo_password?: string | null;
  } | null>(null);

  useEffect(() => {
    setEmail("");
    setPassword("");
    setShowPassword(false);
    formRef.current?.reset();
    if (new URLSearchParams(window.location.search).get("reset") === "success") {
      setResetSuccess(true);
    }
    let mounted = true;
    void apiRequest<{
      demo_mode: boolean;
      demo_email?: string | null;
      demo_password?: string | null;
    }>("/auth/config")
      .then((cfg) => {
        if (mounted) setDemoConfig(cfg);
      })
      .catch(() => {
        if (mounted) setDemoConfig({ demo_mode: false });
      });
    return () => {
      mounted = false;
    };
  }, []);

  async function handleCopy(key: string, value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setCopiedKey(key);
      window.setTimeout(() => {
        setCopiedKey((prev) => (prev === key ? null : prev));
      }, 1500);
    } catch {
      // Clipboard API unavailable
    }
  }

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
      <div className="w-full max-w-md space-y-5">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-panel border border-border bg-surface text-accent shadow-elev-1">
            <Lock className="h-[18px] w-[18px]" strokeWidth={1.75} />
          </div>
          <div>
            <h1 className="text-[24px] font-semibold leading-8 text-text">Sign in to SourceWise</h1>
            <p className="text-[13px] text-text-secondary">
              Functional Application Expert for Project Managers and Business Analysts
            </p>
          </div>
        </div>

        <Panel className="p-6 shadow-elev-2">
          <form
            ref={formRef}
            onSubmit={handleSubmit}
            autoComplete="off"
            className="space-y-4"
            noValidate
          >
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
                name="sw_work_email"
                type="email"
                autoComplete="off"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="pm@company.com"
                className="min-h-[44px] w-full rounded-control border border-border bg-surface px-3 text-[16px] text-text placeholder:text-text-muted sm:text-[14px]"
              />
            </div>

            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <label htmlFor="login-password" className="block text-[13px] font-medium text-text">
                  Password
                </label>
                <Link
                  href="/forgot-password"
                  className="inline-flex min-h-[32px] items-center text-[12px] font-medium text-accent hover:underline"
                >
                  Forgot password?
                </Link>
              </div>
              <div className="relative flex items-center">
                <input
                  id="login-password"
                  name="sw_login_password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="new-password"
                  required
                  value={password}
                  onChange={(e) => {
                    const next = e.target.value;
                    setPassword(next);
                    if (!next) {
                      setShowPassword(false);
                    }
                  }}
                  placeholder="Enter your password"
                  className="sw-no-native-reveal min-h-[44px] w-full rounded-control border border-border bg-surface pl-3 pr-11 text-[16px] text-text placeholder:text-text-muted sm:text-[14px]"
                />
                <button
                  type="button"
                  disabled={password.length === 0}
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  aria-pressed={showPassword}
                  className="absolute right-1 inline-flex h-10 w-10 items-center justify-center rounded-control text-text-secondary transition-colors duration-[var(--motion-fast)] hover:bg-surface-subtle hover:text-text disabled:pointer-events-none disabled:cursor-not-allowed disabled:opacity-40"
                >
                  {showPassword ? (
                    <EyeOff className="h-[18px] w-[18px]" strokeWidth={1.75} />
                  ) : (
                    <Eye className="h-[18px] w-[18px]" strokeWidth={1.75} />
                  )}
                </button>
              </div>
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

        {demoConfig?.demo_mode ? (
          <Panel className="bg-surface-subtle/70 p-4 text-[12px] text-text-secondary">
            <p className="font-semibold text-text">Seeded demo accounts</p>
            <div className="mt-2.5 space-y-2">
              {DEMO_ACCOUNTS.map((acct) => {
                const emailKey = `${acct.email}-email`;
                const passKey = `${acct.email}-password`;
                return (
                  <div
                    key={acct.email}
                    className="rounded-control border border-border bg-surface p-2.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-text">{acct.role}</span>
                      <button
                        type="button"
                        onClick={() => {
                          setEmail(acct.email);
                          setPassword(acct.password);
                          setErrorMsg(null);
                        }}
                        className="rounded-control border border-border bg-surface-subtle px-2 py-0.5 text-[11px] font-medium text-accent hover:bg-accent-wash"
                      >
                        Fill
                      </button>
                    </div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px]">
                      <div className="flex items-center gap-1">
                        <code className="font-mono text-text">{acct.email}</code>
                        <button
                          type="button"
                          onClick={() => void handleCopy(emailKey, acct.email)}
                          aria-label={`Copy ${acct.role} email`}
                          className="inline-flex h-6 items-center gap-1 rounded-control border border-border bg-surface-subtle px-1.5 text-[11px] text-text-secondary hover:text-text"
                        >
                          {copiedKey === emailKey ? (
                            <Check className="h-3 w-3 text-success" strokeWidth={2} />
                          ) : (
                            <Copy className="h-3 w-3" strokeWidth={1.75} />
                          )}
                          <span>{copiedKey === emailKey ? "Copied" : "Copy"}</span>
                        </button>
                      </div>
                      <div className="flex items-center gap-1">
                        <code className="font-mono text-text">{acct.password}</code>
                        <button
                          type="button"
                          onClick={() => void handleCopy(passKey, acct.password)}
                          aria-label={`Copy ${acct.role} password`}
                          className="inline-flex h-6 items-center gap-1 rounded-control border border-border bg-surface-subtle px-1.5 text-[11px] text-text-secondary hover:text-text"
                        >
                          {copiedKey === passKey ? (
                            <Check className="h-3 w-3 text-success" strokeWidth={2} />
                          ) : (
                            <Copy className="h-3 w-3" strokeWidth={1.75} />
                          )}
                          <span>{copiedKey === passKey ? "Copied" : "Copy"}</span>
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </Panel>
        ) : null}
      </div>
    </main>
  );
}
