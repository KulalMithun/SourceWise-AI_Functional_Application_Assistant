"use client";

import React, { useState } from "react";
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
import { TabsBar } from "@/components/ui/TabsBar";
import { useTheme } from "@/lib/theme-context";

const TYPE_SCALE = [
  { px: "12px", label: "Caption & badge label" },
  { px: "13px", label: "Secondary metadata & table text" },
  { px: "15px", label: "Body copy (16px on mobile)" },
  { px: "17px", label: "Section panel title" },
  { px: "20px", label: "Subsection heading" },
  { px: "24px", label: "Page heading" },
  { px: "30px", label: "Feature display heading" },
];

export default function DesignSystemPage() {
  const { theme, toggleTheme } = useTheme();
  const [sampleTab, setSampleTab] = useState("brief");

  return (
    <main className="mx-auto max-w-5xl space-y-6 bg-bg p-6 text-text">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
        <div>
          <h1 className="text-[24px] font-semibold leading-8">SourceWise Design System</h1>
          <p className="text-[13px] text-text-secondary">
            Cool slate neutrals (#F5F7FB / #0B1220), single accent (#1E4FD8), 8/12/16px radii,
            layered shadows, and restrained motion (140ms to 280ms).
          </p>
        </div>
        <Button variant="secondary" onClick={toggleTheme}>
          Theme: {theme} (toggle)
        </Button>
      </div>

      <Panel>
        <PanelHeader title="Color Tokens & Semantic Pill Badges" />
        <div className="flex flex-wrap items-center gap-3 p-5">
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
        <PanelHeader
          title="Buttons, Controls & Tabs"
          description="44px primary & touch targets, subtle inner highlight, pressed scale 0.98, and sliding tab indicator."
        />
        <div className="space-y-4 p-5">
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="primary">Primary Action</Button>
            <Button variant="secondary">Secondary</Button>
            <Button variant="ghost">Ghost</Button>
            <Button variant="danger">Danger</Button>
            <Button variant="primary" loading>
              Saving...
            </Button>
            <Button variant="primary" disabled>
              Disabled
            </Button>
          </div>
          <TabsBar
            tabs={[
              { id: "brief", label: "Functional Brief" },
              { id: "rules", label: "Business Rules", count: 14 },
              { id: "graph", label: "Dependency Graph" },
            ]}
            activeId={sampleTab}
            onChange={setSampleTab}
          />
        </div>
      </Panel>

      <div className="grid gap-4 md:grid-cols-2">
        <Panel className="space-y-2 p-5">
          <h2 className="text-[17px] font-semibold">Typography Scale</h2>
          <div className="divide-y divide-border">
            {TYPE_SCALE.map((item) => (
              <div key={item.px} className="flex items-baseline justify-between py-2">
                <span style={{ fontSize: item.px }} className="font-medium text-text">
                  {item.label}
                </span>
                <span className="font-mono text-[12px] text-text-muted">{item.px}</span>
              </div>
            ))}
          </div>
        </Panel>

        <Panel className="space-y-3 p-5">
          <h2 className="text-[17px] font-semibold">Elevation & Surfaces</h2>
          <div className="grid gap-3">
            <div className="rounded-panel border border-border bg-surface p-3 shadow-elev-1">
              <p className="text-[13px] font-medium">Level 1 (`shadow-elev-1`)</p>
              <p className="text-[12px] text-text-muted">Cards, tables, and resting inputs</p>
            </div>
            <div className="rounded-panel border border-border bg-surface p-3 shadow-elev-2">
              <p className="text-[13px] font-medium">Level 2 (`shadow-elev-2`)</p>
              <p className="text-[12px] text-text-muted">Hovered cards and focused panels</p>
            </div>
            <div className="rounded-dialog border border-border bg-surface p-3 shadow-elev-3">
              <p className="text-[13px] font-medium">Level 3 (`shadow-elev-3`, 16px radius)</p>
              <p className="text-[12px] text-text-muted">Command palette and modals</p>
            </div>
          </div>
        </Panel>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <Panel className="space-y-3 p-5">
          <h2 className="text-[17px] font-semibold">Loading Skeleton</h2>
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
