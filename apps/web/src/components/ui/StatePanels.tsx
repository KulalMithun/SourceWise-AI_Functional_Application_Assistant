import React from "react";
import { AlertCircle, FolderOpen, Lock, AlertTriangle } from "lucide-react";
import { Button } from "./Button";
import { Panel } from "./Card";

export function LoadingSkeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-3" role="status" aria-label="Loading content">
      {Array.from({ length: rows }).map((_, i) => (
        <div
          key={i}
          className="h-14 w-full rounded-panel border border-border bg-surface-subtle opacity-70"
        />
      ))}
      <span className="sr-only">Loading...</span>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  actionLabel,
  onAction,
}: {
  title: string;
  description: string;
  actionLabel?: string;
  onAction?: () => void;
}) {
  return (
    <Panel className="p-8 text-center">
      <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-panel border border-border bg-surface-subtle text-text-secondary">
        <FolderOpen className="h-4 w-4" strokeWidth={1.5} />
      </div>
      <h3 className="mt-3 text-[16px] font-semibold text-text">{title}</h3>
      <p className="mx-auto mt-1 max-w-md text-[13px] text-text-secondary">{description}</p>
      {actionLabel && onAction ? (
        <div className="mt-4">
          <Button variant="primary" onClick={onAction}>
            {actionLabel}
          </Button>
        </div>
      ) : null}
    </Panel>
  );
}

export function ErrorState({
  title = "Unable to load data",
  detail,
  onRetry,
}: {
  title?: string;
  detail: string;
  onRetry?: () => void;
}) {
  return (
    <Panel className="border-danger/30 bg-danger-bg/40 p-5" role="alert">
      <div className="flex items-start gap-3">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-danger" strokeWidth={1.5} />
        <div className="flex-1">
          <h3 className="text-[14px] font-semibold text-danger">{title}</h3>
          <p className="mt-1 text-[13px] text-text-secondary">{detail}</p>
          {onRetry ? (
            <div className="mt-3">
              <Button size="sm" onClick={onRetry}>
                Retry
              </Button>
            </div>
          ) : null}
        </div>
      </div>
    </Panel>
  );
}

export function PartialFailureBanner({
  title,
  detail,
  action,
}: {
  title: string;
  detail: string;
  action?: React.ReactNode;
}) {
  return (
    <div
      role="status"
      className="flex flex-wrap items-center justify-between gap-3 rounded-panel border border-warning/30 bg-warning-bg px-4 py-3"
    >
      <div className="flex items-start gap-2.5">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" strokeWidth={1.5} />
        <div>
          <p className="text-[13px] font-semibold text-warning">{title}</p>
          <p className="text-[13px] text-text-secondary">{detail}</p>
        </div>
      </div>
      {action}
    </div>
  );
}

export function NoPermissionState({
  title = "Access restricted",
  description = "Your account does not have permission to view this resource. Ask an administrator to assign access.",
}: {
  title?: string;
  description?: string;
}) {
  return (
    <Panel className="p-8 text-center">
      <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-panel border border-border bg-surface-subtle text-text-secondary">
        <Lock className="h-4 w-4" strokeWidth={1.5} />
      </div>
      <h3 className="mt-3 text-[16px] font-semibold text-text">{title}</h3>
      <p className="mx-auto mt-1 max-w-md text-[13px] text-text-secondary">{description}</p>
    </Panel>
  );
}
