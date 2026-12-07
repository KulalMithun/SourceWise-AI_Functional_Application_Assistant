"use client";

import React from "react";
import { Badge, ConfidenceBadge, StatusBadge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Panel, PanelHeader } from "@/components/ui/Card";
import {
  EmptyState,
  ErrorState,
  LoadingSkeleton,
  NoPermissionState,
  PartialFailureBanner,
} from "@/components/ui/StatePanels";
import { useTheme } from "@/lib/theme-context";

export default function DesignSystemPage() {
  const { theme, toggleTheme } = useTheme();

  return (
    <main className="mx-auto max-w-5xl space-y-6 bg-bg p-6 text-text">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
        <div>
          <h1 className="text-[24px] font-semibold leading-8">SourceWise Design System</h1>
          <p className="text-[13px] text-text-secondary">
            Cool slate neutrals, single restrained blue accent (#1E4FD8), 4px spacing grid, 6px/8px
            radii, and accessible state components.
          </p>
        </div>
        <Button variant="secondary" onClick={toggleTheme}>
          Theme: {theme} (toggle)
        </Button>
      </div>

      <Panel>
        <PanelHeader title="Color Tokens & Semantic Badges" />
        <div className="flex flex-wrap items-center gap-3 p-4">
          <ConfidenceBadge confidence="high" />
          <ConfidenceBadge confidence="medium" />
          <ConfidenceBadge confidence="low" />
          <StatusBadge status="ready" />
          <StatusBadge status="running" />
          <StatusBadge status="failed" />
          <Badge tone="accent">Accent Action</Badge>
        </div>
      </Panel>

      <Panel>
        <PanelHeader title="Buttons & Controls" />
        <div className="flex flex-wrap items-center gap-3 p-4">
          <Button variant="primary">Primary Action</Button>
          <Button variant="secondary">Secondary</Button>
          <Button variant="ghost">Ghost</Button>
          <Button variant="danger">Danger</Button>
          <Button variant="primary" disabled>
            Disabled
          </Button>
        </div>
      </Panel>

      <div className="grid gap-4 md:grid-cols-2">
        <Panel className="p-4 space-y-3">
          <h2 className="text-[16px] font-semibold">Loading Skeleton</h2>
          <LoadingSkeleton rows={2} />
        </Panel>
        <ErrorState
          title="Sample Error State"
          detail="Repository clone timed out after 120 seconds. Check network connectivity and retry."
          onRetry={() => {}}
        />
      </div>

      <PartialFailureBanner
        title="Partial Fallback Warning"
        detail="3 files used the generic parser; extracted items are marked lower confidence."
      />

      <div className="grid gap-4 md:grid-cols-2">
        <EmptyState
          title="Sample Empty State"
          description="Connect a GitHub or GitLab repository to inspect its functional brief."
          actionLabel="Connect repository"
          onAction={() => {}}
        />
        <NoPermissionState />
      </div>
    </main>
  );
}
