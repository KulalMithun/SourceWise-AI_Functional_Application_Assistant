import React from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { ConfidenceBadge, StatusBadge } from "@/components/ui/Badge";
import {
  EmptyState,
  ErrorState,
  LoadingSkeleton,
  NoPermissionState,
  PartialFailureBanner,
} from "@/components/ui/StatePanels";
import { DataTable } from "@/components/ui/DataTable";

describe("UI State & Semantic Components", () => {
  it("renders confidence badges with explicit text labels (never color alone)", () => {
    render(
      <div>
        <ConfidenceBadge confidence="high" />
        <ConfidenceBadge confidence="medium" />
        <ConfidenceBadge confidence="low" />
        <StatusBadge status="ready" />
      </div>
    );
    expect(screen.getByText("Confidence: High")).toBeInTheDocument();
    expect(screen.getByText("Confidence: Medium")).toBeInTheDocument();
    expect(screen.getByText("Confidence: Low")).toBeInTheDocument();
    expect(screen.getByText("ready")).toBeInTheDocument();
  });

  it("renders loading, empty, error, partial-failure, and no-permission states", () => {
    const onRetry = vi.fn();
    const onAction = vi.fn();

    render(
      <div>
        <LoadingSkeleton rows={2} />
        <EmptyState
          title="No projects"
          description="Connect a repository"
          actionLabel="Connect"
          onAction={onAction}
        />
        <ErrorState detail="Network timeout" requestId="req-abc-123" onRetry={onRetry} />
        <PartialFailureBanner title="Partial parse" detail="Some files used fallback" />
        <NoPermissionState />
      </div>
    );

    expect(screen.getByRole("status", { name: "Loading content" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Connect" }));
    expect(onAction).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetry).toHaveBeenCalledTimes(1);

    expect(screen.getByText("Request ID: req-abc-123")).toBeInTheDocument();
    const reportLink = screen.getByRole("link", { name: "Report this issue" });
    expect(reportLink).toHaveAttribute("href", expect.stringContaining("req-abc-123"));
    expect(screen.getByText("Access restricted")).toBeInTheDocument();
    expect(screen.getByText("Partial parse")).toBeInTheDocument();
  });

  it("filters rows in DataTable", () => {
    const rows = [
      { id: "1", name: "Sales Order Rule", module: "sales" },
      { id: "2", name: "Purchase Approval Rule", module: "purchase" },
    ];
    render(
      <DataTable
        rows={rows}
        rowKey={(r) => r.id}
        searchPlaceholder="Search rules..."
        searchFilter={(r, q) => r.name.toLowerCase().includes(q)}
        columns={[
          { key: "name", header: "Rule", render: (r) => r.name },
          { key: "module", header: "Module", render: (r) => r.module },
        ]}
      />
    );
    fireEvent.change(screen.getByPlaceholderText("Search rules..."), {
      target: { value: "purchase" },
    });
    expect(screen.queryByText("Sales Order Rule")).not.toBeInTheDocument();
    expect(screen.getAllByText("Purchase Approval Rule").length).toBeGreaterThanOrEqual(1);
  });
});
