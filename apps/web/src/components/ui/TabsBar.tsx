"use client";

import React, { useEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";

export interface TabOption {
  id: string;
  label: string;
  count?: number;
}

export function TabsBar({
  tabs,
  activeId,
  onChange,
  ariaLabel = "View switcher",
}: {
  tabs: TabOption[];
  activeId: string;
  onChange: (id: string) => void;
  ariaLabel?: string;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [indicator, setIndicator] = useState<{ left: number; width: number } | null>(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const activeButton = container.querySelector<HTMLButtonElement>(
      `button[data-tab-id="${activeId}"]`
    );
    if (!activeButton) return;
    setIndicator({
      left: activeButton.offsetLeft,
      width: activeButton.offsetWidth,
    });
  }, [activeId, tabs]);

  return (
    <div
      ref={containerRef}
      role="tablist"
      aria-label={ariaLabel}
      className="relative inline-flex max-w-full flex-wrap items-center gap-1 rounded-control border border-border bg-surface-subtle p-1"
    >
      {indicator ? (
        <span
          aria-hidden="true"
          className="pointer-events-none absolute bottom-1 top-1 rounded-[6px] bg-surface shadow-elev-1 transition-[transform,width] duration-[var(--motion-fast)] ease-[var(--motion-ease)]"
          style={{
            width: `${indicator.width}px`,
            transform: `translateX(${indicator.left - 4}px)`,
          }}
        />
      ) : null}
      {tabs.map((tab) => {
        const selected = tab.id === activeId;
        return (
          <button
            key={tab.id}
            type="button"
            role="tab"
            data-tab-id={tab.id}
            aria-selected={selected}
            onClick={() => onChange(tab.id)}
            className={cn(
              "relative z-10 inline-flex min-h-[36px] items-center gap-1.5 rounded-[6px] px-3 py-1.5 text-[13px] font-medium transition-colors duration-[var(--motion-fast)] [@media(pointer:coarse)]:min-h-[44px]",
              selected ? "text-text" : "text-text-secondary hover:text-text"
            )}
          >
            <span>{tab.label}</span>
            {typeof tab.count === "number" ? (
              <span className="rounded-full bg-surface-subtle px-1.5 py-0.5 text-[11px] tabular-nums text-text-muted">
                {tab.count}
              </span>
            ) : null}
          </button>
        );
      })}
    </div>
  );
}
