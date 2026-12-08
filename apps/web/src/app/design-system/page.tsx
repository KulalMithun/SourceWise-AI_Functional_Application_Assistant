"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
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
import { useAuth } from "@/lib/auth-context";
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
  const { user } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const [sampleTab, setSampleTab] = useState("brief");
  const [lastAction, setLastAction] = useState(
    "Click any control below to test interactive state."
  );
  const [simSaving, setSimSaving] = useState(false);

  useEffect(() => {
    if (!simSaving) return;
    const timer = window.setTimeout(() => {
      setSimSaving(false);
      setLastAction("Save simulation finished.");
    }, 900);
    return () => window.clearTimeout(timer);
  }, [simSaving]);

  const backHref = user ? "/projects" : "/login";
  const backLabel = user ? "Back to Projects" : "Back to Sign in";

  return (
    <main className="mx-auto max-w-5xl space-y-6 bg-bg p-6 text-text">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
        <div className="space-y-2">
          <Link
            href={backHref}
            className="inline-flex min-h-[44px] lg:min-h-[36px] [@media(pointer:coarse)]:min-h-[44px] items-center gap-1.5 rounded-control border border-border bg-surface px-3 text-[13px] font-medium text-text shadow-elev-1 hover:bg-surface-subtle"
          >
            <ArrowLeft className="h-4 w-4" strokeWidth={1.75} />
            {backLabel}
          </Link>
          <div>
            <h1 className="text-[24px] font-semibold leading-8">SourceWise Design System</h1>
            <p className="text-[13px] text-text-secondary">
              Cool slate neutrals (#F5F7FB / #0B1220), single accent (#1E4FD8), 8/12/16px radii,
              layered shadows, and restrained motion (140ms to 280ms).
            </p>
          </div>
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
            <Button variant="primary" onClick={() => setLastAction("Primary Action activated.")}>
              Primary Action
            </Button>
            <Button
              variant="secondary"
              onClick={() => setLastAction("Secondary Action activated.")}
            >
              Secondary
            </Button>
            <Button variant="ghost" onClick={() => setLastAction("Ghost Action activated.")}>
              Ghost
            </Button>
            <Button variant="danger" onClick={() => setLastAction("Danger Action activated.")}>
              Danger
            </Button>
            <Button
              variant="primary"
              loading={simSaving}
              onClick={() => {
                setSimSaving(true);
                setLastAction("Simulating async save (900ms)...");
              }}
            >
              {simSaving ? "Saving..." : "Simulate Save"}
            </Button>
            <Button variant="primary" disabled>
              Disabled
            </Button>
          </div>
          <p className="text-[12px] text-text-secondary" role="status">
            {lastAction}
          </p>
          <TabsBar
            tabs={[
              { id: "brief", label: "Functional Brief" },
              { id: "rules", label: "Business Rules", count: 14 },
              { id: "graph", label: "Dependency Graph" },
            ]}
            activeId={sampleTab}
            onChange={(id) => {
              setSampleTab(id);
              setLastAction(`Selected tab: ${id}`);
            }}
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
              <p className="text-[13px] font-medium">
                Level 1 (<code className="font-mono text-[12px]">shadow-elev-1</code>)
              </p>
              <p className="text-[12px] text-text-muted">Cards, tables, and resting inputs</p>
            </div>
            <div className="rounded-panel border border-border bg-surface p-3 shadow-elev-2">
              <p className="text-[13px] font-medium">
                Level 2 (<code className="font-mono text-[12px]">shadow-elev-2</code>)
              </p>
              <p className="text-[12px] text-text-muted">Hovered cards and focused panels</p>
            </div>
            <div className="rounded-dialog border border-border bg-surface p-3 shadow-elev-3">
              <p className="text-[13px] font-medium">
                Level 3 (<code className="font-mono text-[12px]">shadow-elev-3</code>, 16px radius)
              </p>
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
          onRetry={() => setLastAction("Retry action triggered from ErrorState.")}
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
          onAction={() => setLastAction("Connect repository triggered from EmptyState.")}
        />
        <NoPermissionState />
      </div>
    </main>
  );
}
