import React from "react";
import { cn } from "@/lib/utils";

export type BadgeTone = "neutral" | "accent" | "success" | "warning" | "danger" | "info";

const TONE_STYLES: Record<BadgeTone, string> = {
  neutral: "bg-surface-subtle text-text-secondary border-border",
  accent: "bg-accent-tint text-accent border-border-strong",
  success: "bg-success-bg text-success border-success/25",
  warning: "bg-warning-bg text-warning border-warning/25",
  danger: "bg-danger-bg text-danger border-danger/25",
  info: "bg-info-bg text-info border-info/25",
};

export function Badge({
  tone = "neutral",
  className,
  children,
}: {
  tone?: BadgeTone;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-control border px-2 py-0.5 text-[12px] font-medium leading-4 tabular-nums",
        TONE_STYLES[tone],
        className
      )}
    >
      {children}
    </span>
  );
}

export function ConfidenceBadge({ confidence }: { confidence: string }) {
  const normalized = confidence.toLowerCase();
  if (normalized === "high") {
    return <Badge tone="success">Confidence: High</Badge>;
  }
  if (normalized === "low") {
    return <Badge tone="danger">Confidence: Low</Badge>;
  }
  return <Badge tone="warning">Confidence: Medium</Badge>;
}

export function StatusBadge({ status }: { status: string }) {
  const s = status.toLowerCase();
  if (s === "ready" || s === "completed") {
    return <Badge tone="success">{status}</Badge>;
  }
  if (s === "failed") {
    return <Badge tone="danger">{status}</Badge>;
  }
  if (s === "running" || s === "ingesting" || s === "generating") {
    return <Badge tone="info">{status}</Badge>;
  }
  if (s === "queued" || s === "pending") {
    return <Badge tone="warning">{status}</Badge>;
  }
  return <Badge tone="neutral">{status}</Badge>;
}
