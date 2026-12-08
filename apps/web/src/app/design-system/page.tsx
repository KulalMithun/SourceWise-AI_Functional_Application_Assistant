"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, CheckCircle2 } from "lucide-react";
import { AppShell } from "@/components/shell/AppShell";
import { Badge, ConfidenceBadge, StatusBadge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Panel, PanelHeader } from "@/components/ui/Card";
import { SelectMenu } from "@/components/ui/SelectMenu";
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
  { px: "14px", label: "Secondary metadata & table text" },
  { px: "16px", label: "Body copy" },
  { px: "18px", label: "Section panel title" },
  { px: "20px", label: "Subsection heading" },
  { px: "24px", label: "Page heading" },
  { px: "30px", label: "Feature display heading" },
];

export default function DesignSystemPage() {
  const { user, loading: authLoading } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const [sampleTab, setSampleTab] = useState("brief");
  const [sampleOption, setSampleOption] = useState("orders");
  const [lastAction, setLastAction] = useState(
    "Click any button, dropdown, or tab below to test live state."
  );
  const [simSaving, setSimSaving] = useState(false);
  const [showSkeleton, setShowSkeleton] = useState(true);
  const [errorDemoState, setErrorDemoState] = useState<"error" | "retrying" | "recovered">("error");

  useEffect(() => {
    if (!simSaving) return;
    const timer = window.setTimeout(() => {
      setSimSaving(false);
      setLastAction("Save simulation finished.");
    }, 900);
    return () => window.clearTimeout(timer);
  }, [simSaving]);

  useEffect(() => {
    if (errorDemoState !== "retrying") return;
    const timer = window.setTimeout(() => {
      setErrorDemoState("recovered");
    }, 500);
    return () => window.clearTimeout(timer);
  }, [errorDemoState]);

  const content = (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
        <div className="space-y-2">
          {!user ? (
            <Link
              href="/login"
              className="inline-flex min-h-[44px] lg:min-h-[36px] [@media(pointer:coarse)]:min-h-[44px] items-center gap-1.5 rounded-control border border-border bg-surface px-3 text-[14px] font-medium text-text shadow-elev-1 hover:bg-surface-subtle"
            >
              <ArrowLeft className="h-4 w-4" strokeWidth={1.75} />
              Back to Sign in
            </Link>
          ) : null}
          <div>
            <h1 className="text-[24px] font-semibold leading-8 text-text">
              SourceWise Design System
            </h1>
            <p className="text-[14px] text-text-secondary">
              Light-first slate neutrals (#F5F7FB), accent (#1E4FD8), curved 8/12/16px radii,
              layered shadows, and crisp accessible typography.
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
          title="Buttons, Curved Menus & Interactive Tabs"
          description="Unified curved controls with working async feedback and live tab switching."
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
            <SelectMenu
              ariaLabel="Sample module menu"
              value={sampleOption}
              onChange={(val) => {
                setSampleOption(val);
                setLastAction(`Selected module menu option: ${val}`);
              }}
              searchable
              searchPlaceholder="Search module..."
              className="w-[210px]"
              options={[
                { value: "orders", label: "Sales Orders" },
                { value: "purchasing", label: "Purchase Orders" },
                { value: "inventory", label: "Inventory & Warehousing" },
                { value: "billing", label: "Billing & Invoicing" },
              ]}
            />
          </div>
          <p className="text-[13px] font-medium text-text-secondary" role="status">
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
              setLastAction(`Switched preview tab to ${id}.`);
            }}
          />
          <div className="rounded-panel border border-border bg-accent-tint/50 p-4 text-[14px] text-text">
            {sampleTab === "brief" ? (
              <p>
                <strong>Functional Brief Preview:</strong> Summarizes order checks, warehouse stock
                dispatch, and billing rules in plain language for business managers.
              </p>
            ) : sampleTab === "rules" ? (
              <p>
                <strong>Business Rules Preview (14 verified):</strong> Supplier purchase orders
                above 5,000 dollars require Finance Manager approval before submission.
              </p>
            ) : (
              <p>
                <strong>Dependency Graph Preview:</strong> Sales Orders submits stock reservations
                to Inventory & Warehousing and triggers invoice creation in Billing & Invoicing.
              </p>
            )}
          </div>
        </div>
      </Panel>

      <div className="grid gap-4 md:grid-cols-2">
        <Panel className="space-y-2 p-5">
          <h2 className="text-[18px] font-semibold">Typography Scale</h2>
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
          <h2 className="text-[18px] font-semibold">Elevation & Surfaces</h2>
          <div className="grid gap-3">
            <div className="rounded-panel border border-border bg-surface p-3 shadow-elev-1">
              <p className="text-[14px] font-medium">
                Level 1 (<code className="font-mono text-[12px]">shadow-elev-1</code>)
              </p>
              <p className="text-[13px] text-text-muted">Cards, tables, and resting inputs</p>
            </div>
            <div className="rounded-panel border border-border bg-surface p-3 shadow-elev-2">
              <p className="text-[14px] font-medium">
                Level 2 (<code className="font-mono text-[12px]">shadow-elev-2</code>)
              </p>
              <p className="text-[13px] text-text-muted">Hovered cards and focused panels</p>
            </div>
            <div className="rounded-dialog border border-border bg-surface p-3 shadow-elev-3">
              <p className="text-[14px] font-medium">
                Level 3 (<code className="font-mono text-[12px]">shadow-elev-3</code>, 16px radius)
              </p>
              <p className="text-[13px] text-text-muted">Command palette, dropdowns, and modals</p>
            </div>
          </div>
        </Panel>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <Panel className="space-y-3 p-5">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-[18px] font-semibold">Loading Skeleton</h2>
            <Button size="sm" variant="secondary" onClick={() => setShowSkeleton((prev) => !prev)}>
              {showSkeleton ? "Preview loaded state" : "Show loading skeleton"}
            </Button>
          </div>
          {showSkeleton ? (
            <LoadingSkeleton rows={2} />
          ) : (
            <div className="rounded-control border border-border bg-surface-subtle/50 p-3 text-[14px] text-text-secondary">
              Loaded sample content card cleanly replaces the loading shimmer when data arrives.
            </div>
          )}
        </Panel>

        {errorDemoState === "error" ? (
          <ErrorState
            title="Sample Error State"
            detail="Repository clone timed out after 120 seconds. Check network connectivity and retry."
            onRetry={() => setErrorDemoState("retrying")}
          />
        ) : errorDemoState === "retrying" ? (
          <Panel className="space-y-3 p-5">
            <h2 className="text-[18px] font-semibold">Retrying connection...</h2>
            <LoadingSkeleton rows={1} />
          </Panel>
        ) : (
          <Panel className="flex flex-col justify-between gap-3 border-success/30 bg-success-bg/50 p-5">
            <div className="flex items-start gap-2.5 text-success">
              <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0" strokeWidth={1.75} />
              <div>
                <h2 className="text-[16px] font-semibold">Recovered cleanly after retry</h2>
                <p className="mt-0.5 text-[14px] text-text-secondary">
                  The sample retry flow succeeded and restored normal state.
                </p>
              </div>
            </div>
            <div>
              <Button size="sm" variant="secondary" onClick={() => setErrorDemoState("error")}>
                Trigger sample error again
              </Button>
            </div>
          </Panel>
        )}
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
    </div>
  );

  if (!authLoading && user) {
    return <AppShell>{content}</AppShell>;
  }

  return <main className="mx-auto max-w-5xl bg-bg p-6 text-text">{content}</main>;
}
