"use client";

import React from "react";
import { CheckCircle2, Circle } from "lucide-react";

export function evaluatePasswordRules(
  password: string,
  email?: string | null,
  confirmPassword?: string
) {
  const normalized = password.trim().toLowerCase();
  const normalizedEmail = (email || "").trim().toLowerCase();
  const localPart = normalizedEmail.includes("@") ? normalizedEmail.split("@", 1)[0] || "" : "";
  const notMatchingEmail =
    normalized.length > 0 &&
    (!normalizedEmail ||
      (normalized !== normalizedEmail && (localPart.length < 4 || normalized !== localPart)));

  const rules = [
    { label: "At least 10 characters", met: password.length >= 10 },
    { label: "At least one uppercase letter", met: /[A-Z]/.test(password) },
    { label: "At least one lowercase letter", met: /[a-z]/.test(password) },
    {
      label: "At least one number or special character",
      met: /[0-9!@#$%^&*()_+\-=[\]{};':"\\|,.<>/?]/.test(password),
    },
    ...(email ? [{ label: "Does not match your email address", met: notMatchingEmail }] : []),
    ...(confirmPassword !== undefined
      ? [
          {
            label: "Passwords match",
            met: password.length > 0 && password === confirmPassword,
          },
        ]
      : []),
  ];

  const metCount = rules.filter((r) => r.met).length;
  const allMet = metCount === rules.length;
  return { rules, metCount, total: rules.length, allMet };
}

export function PasswordChecklist({
  password,
  confirmPassword,
  email,
}: {
  password: string;
  confirmPassword?: string;
  email?: string | null;
}) {
  const { rules, metCount, total } = evaluatePasswordRules(password, email, confirmPassword);
  const pct = Math.round((metCount / Math.max(1, total)) * 100);

  return (
    <div className="space-y-2 rounded-control border border-border bg-surface-subtle/50 p-3 text-[12px]">
      <div className="flex items-center justify-between text-text-secondary">
        <span className="font-medium">Password requirements</span>
        <span className="tabular-nums">
          {metCount}/{total} met
        </span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface-subtle">
        <div
          className="h-full rounded-full bg-accent transition-[width] duration-[var(--motion-base)] ease-[var(--motion-ease)]"
          style={{ width: `${pct}%` }}
        />
      </div>
      <ul className="space-y-1">
        {rules.map((rule) => (
          <li
            key={rule.label}
            className={`flex items-center gap-1.5 ${rule.met ? "text-success" : "text-text-muted"}`}
          >
            {rule.met ? (
              <CheckCircle2
                className="h-3.5 w-3.5 shrink-0"
                strokeWidth={1.75}
                aria-hidden="true"
              />
            ) : (
              <Circle className="h-3.5 w-3.5 shrink-0" strokeWidth={1.75} aria-hidden="true" />
            )}
            <span>{rule.label}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
