"use client";

import React, { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { Search, ArrowRight } from "lucide-react";

interface PaletteItem {
  label: string;
  section: string;
  href: string;
}

export function CommandPalette({
  activeProjectId,
  isAdmin,
}: {
  activeProjectId?: string;
  isAdmin?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const router = useRouter();

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((prev) => !prev);
      } else if (e.key === "Escape") {
        setOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const items = useMemo<PaletteItem[]>(() => {
    const base: PaletteItem[] = [
      { label: "All Projects", section: "Workspace", href: "/projects" },
      { label: "Settings & Sessions", section: "Account", href: "/settings" },
      { label: "Design System Tokens", section: "Reference", href: "/design-system" },
    ];
    if (isAdmin) {
      base.push({ label: "Admin: Users, Access & Usage", section: "Admin", href: "/admin" });
    }
    if (activeProjectId) {
      base.unshift(
        {
          label: "Project Functional Brief",
          section: "Active Project",
          href: `/projects/${activeProjectId}`,
        },
        {
          label: "Functional Q&A Split-Pane",
          section: "Active Project",
          href: `/projects/${activeProjectId}/qa`,
        },
        {
          label: "Enhancement Impact Analysis",
          section: "Active Project",
          href: `/projects/${activeProjectId}/impact`,
        },
        {
          label: "Knowledge Explorer & Graph",
          section: "Active Project",
          href: `/projects/${activeProjectId}/knowledge`,
        },
        {
          label: "Documentation (DOCX / PDF)",
          section: "Active Project",
          href: `/projects/${activeProjectId}/documents`,
        },
        {
          label: "Ingestion Runs & Progress",
          section: "Active Project",
          href: `/projects/${activeProjectId}/ingestion`,
        }
      );
    }
    return base;
  }, [activeProjectId, isAdmin]);

  const filtered = items.filter((item) =>
    `${item.section} ${item.label}`.toLowerCase().includes(query.trim().toLowerCase())
  );

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="hidden h-9 items-center gap-2 rounded-control border border-border bg-surface-subtle px-2.5 text-[12px] text-text-secondary transition-colors duration-[var(--motion-fast)] hover:text-text sm:inline-flex [@media(pointer:coarse)]:min-h-[44px]"
        title="Open command palette"
      >
        <Search className="h-[18px] w-[18px]" strokeWidth={1.75} />
        <span>Quick jump</span>
        <kbd className="rounded border border-border bg-surface px-1.5 py-0.5 font-mono text-[11px]">
          Ctrl+K
        </kbd>
      </button>
    );
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/40 p-0 pt-[env(safe-area-inset-top)] sm:p-4 sm:pt-20"
      role="dialog"
      aria-modal="true"
      aria-label="Command palette"
      onClick={() => setOpen(false)}
    >
      <div
        className="flex h-[100dvh] w-full flex-col bg-surface sm:h-auto sm:max-w-lg sm:rounded-dialog sm:border sm:border-border sm:shadow-elev-3"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2 border-b border-border px-3 py-2.5">
          <Search className="h-4 w-4 text-text-muted" strokeWidth={1.5} />
          <input
            autoFocus
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Jump to screen..."
            aria-label="Jump to screen"
            className="min-h-[44px] w-full bg-transparent text-[16px] text-text outline-none placeholder:text-text-muted sm:min-h-0 sm:text-[14px]"
          />
          <button
            type="button"
            onClick={() => setOpen(false)}
            className="inline-flex min-h-[44px] items-center rounded-control border border-border px-2.5 text-[13px] text-text-secondary sm:hidden"
          >
            Close
          </button>
        </div>
        <ul className="max-h-72 overflow-y-auto p-1.5">
          {filtered.length === 0 ? (
            <li className="px-3 py-4 text-center text-[13px] text-text-muted">
              No matching views.
            </li>
          ) : (
            filtered.map((item) => (
              <li key={item.href}>
                <button
                  type="button"
                  onClick={() => {
                    setOpen(false);
                    setQuery("");
                    router.push(item.href);
                  }}
                  className="flex w-full items-center justify-between rounded-control px-3 py-2 text-left text-[13px] text-text hover:bg-surface-subtle"
                >
                  <div>
                    <span className="mr-2 text-[11px] font-medium uppercase tracking-wide text-text-muted">
                      {item.section}
                    </span>
                    <span>{item.label}</span>
                  </div>
                  <ArrowRight className="h-3.5 w-3.5 text-text-muted" strokeWidth={1.5} />
                </button>
              </li>
            ))
          )}
        </ul>
      </div>
    </div>
  );
}
