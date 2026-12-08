"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  BookOpen,
  FileText,
  FolderKanban,
  GitBranch,
  LogOut,
  Menu,
  MessageSquare,
  Moon,
  Palette,
  Settings,
  Shield,
  Sun,
  X,
} from "lucide-react";
import { apiRequest, type Paginated, type ProjectItem } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import { useTheme } from "@/lib/theme-context";
import { cn } from "@/lib/utils";
import { CommandPalette } from "./CommandPalette";

export function AppShell({
  projectId,
  children,
}: {
  projectId?: string;
  children: React.ReactNode;
}) {
  const { user, loading, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const pathname = usePathname();
  const router = useRouter();
  const [mobileOpen, setMobileOpen] = useState(false);
  const drawerRef = useRef<HTMLDivElement | null>(null);
  const menuBtnRef = useRef<HTMLButtonElement | null>(null);

  const { data: projectsData } = useQuery({
    queryKey: ["projects-nav"],
    queryFn: () => apiRequest<Paginated<ProjectItem>>("/projects?limit=50"),
    enabled: Boolean(user),
  });

  useEffect(() => {
    setMobileOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!loading && !user) {
      router.replace("/login");
    }
  }, [loading, user, router]);

  useEffect(() => {
    if (!mobileOpen) return;
    const container = drawerRef.current;
    const focusables = container?.querySelectorAll<HTMLElement>(
      'a[href], button:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])'
    );
    const first = focusables?.[0];
    const last = focusables?.[focusables.length - 1];
    first?.focus();

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setMobileOpen(false);
        menuBtnRef.current?.focus();
      } else if (e.key === "Tab" && first && last) {
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileOpen]);

  if (loading || !user) {
    return (
      <div className="flex min-h-[100dvh] items-center justify-center bg-bg text-[13px] text-text-secondary">
        Verifying session...
      </div>
    );
  }

  const projects = projectsData?.items || [];
  const activeProject = projects.find((p) => p.id === projectId);

  const projectNav = projectId
    ? [
        { href: `/projects/${projectId}`, label: "Functional Brief", icon: BookOpen },
        { href: `/projects/${projectId}/qa`, label: "Functional Q&A", icon: MessageSquare },
        { href: `/projects/${projectId}/impact`, label: "Impact Analysis", icon: GitBranch },
        {
          href: `/projects/${projectId}/knowledge`,
          label: "Knowledge Explorer",
          icon: FolderKanban,
        },
        { href: `/projects/${projectId}/documents`, label: "Documents", icon: FileText },
        { href: `/projects/${projectId}/ingestion`, label: "Ingestion Runs", icon: Activity },
      ]
    : [];

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between p-3">
      <div className="space-y-5">
        <div className="flex items-center justify-between px-2">
          <Link href="/projects" className="text-[15px] font-semibold tracking-tight text-text">
            SourceWise
          </Link>
          <span className="rounded-control border border-border px-1.5 py-0.5 text-[11px] font-medium text-text-muted">
            v1
          </span>
        </div>

        <nav aria-label="Workspace navigation" className="space-y-1">
          <p className="px-2 pb-1 text-[11px] font-semibold uppercase tracking-wider text-text-muted">
            Workspace
          </p>
          <Link
            href="/projects"
            onClick={() => setMobileOpen(false)}
            className={cn(
              "flex items-center gap-2.5 rounded-control px-2.5 py-1.5 text-[13px] font-medium",
              pathname === "/projects"
                ? "bg-accent-tint text-accent"
                : "text-text-secondary hover:bg-surface-subtle hover:text-text"
            )}
          >
            <FolderKanban className="h-4 w-4" strokeWidth={1.5} />
            Projects
          </Link>
          {user.role === "admin" ? (
            <Link
              href="/admin"
              onClick={() => setMobileOpen(false)}
              className={cn(
                "flex items-center gap-2.5 rounded-control px-2.5 py-1.5 text-[13px] font-medium",
                pathname.startsWith("/admin")
                  ? "bg-accent-tint text-accent"
                  : "text-text-secondary hover:bg-surface-subtle hover:text-text"
              )}
            >
              <Shield className="h-4 w-4" strokeWidth={1.5} />
              Admin & Access
            </Link>
          ) : null}
          <Link
            href="/settings"
            onClick={() => setMobileOpen(false)}
            className={cn(
              "flex items-center gap-2.5 rounded-control px-2.5 py-1.5 text-[13px] font-medium",
              pathname.startsWith("/settings")
                ? "bg-accent-tint text-accent"
                : "text-text-secondary hover:bg-surface-subtle hover:text-text"
            )}
          >
            <Settings className="h-4 w-4" strokeWidth={1.5} />
            Settings
          </Link>
          <Link
            href="/design-system"
            onClick={() => setMobileOpen(false)}
            className={cn(
              "flex items-center gap-2.5 rounded-control px-2.5 py-1.5 text-[13px] font-medium",
              pathname.startsWith("/design-system")
                ? "bg-accent-tint text-accent"
                : "text-text-secondary hover:bg-surface-subtle hover:text-text"
            )}
          >
            <Palette className="h-4 w-4" strokeWidth={1.5} />
            Design System
          </Link>
        </nav>

        {projectNav.length > 0 ? (
          <nav aria-label="Active project navigation" className="space-y-1">
            <p className="truncate px-2 pb-1 text-[11px] font-semibold uppercase tracking-wider text-text-muted">
              {activeProject?.name || "Project"}
            </p>
            {projectNav.map((item) => {
              const Icon = item.icon;
              const active = pathname === item.href;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setMobileOpen(false)}
                  className={cn(
                    "flex items-center gap-2.5 rounded-control px-2.5 py-1.5 text-[13px] font-medium",
                    active
                      ? "bg-accent-tint text-accent"
                      : "text-text-secondary hover:bg-surface-subtle hover:text-text"
                  )}
                >
                  <Icon className="h-4 w-4" strokeWidth={1.5} />
                  {item.label}
                </Link>
              );
            })}
          </nav>
        ) : null}
      </div>

      <div className="border-t border-border pt-3">
        <div className="px-2 pb-2">
          <p className="truncate text-[13px] font-medium text-text">{user.full_name}</p>
          <p className="truncate text-[12px] text-text-muted">
            {user.email} · {user.role}
          </p>
        </div>
        <button
          type="button"
          onClick={async () => {
            await logout();
            router.replace("/login");
          }}
          className="flex w-full items-center gap-2 rounded-control px-2.5 py-1.5 text-[13px] text-text-secondary hover:bg-surface-subtle hover:text-text"
        >
          <LogOut className="h-4 w-4" strokeWidth={1.5} />
          Sign out
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-[100dvh] bg-bg text-text">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-control focus:bg-accent-solid focus:px-3 focus:py-2 focus:text-[13px] focus:font-medium focus:text-white"
      >
        Skip to main content
      </a>

      {/* Desktop Sidebar */}
      <aside className="hidden w-60 shrink-0 border-r border-border bg-surface lg:block">
        {sidebarContent}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen ? (
        <div
          className="fixed inset-0 z-40 flex lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Navigation drawer"
        >
          <div
            ref={drawerRef}
            className="w-72 max-w-[85vw] overflow-y-auto border-r border-border bg-surface pb-[env(safe-area-inset-bottom)] pt-[env(safe-area-inset-top)]"
          >
            <div className="flex items-center justify-end border-b border-border px-3 py-2">
              <button
                type="button"
                onClick={() => {
                  setMobileOpen(false);
                  menuBtnRef.current?.focus();
                }}
                className="inline-flex h-11 w-11 items-center justify-center rounded-control border border-border text-text-secondary hover:text-text"
                aria-label="Close navigation menu"
              >
                <X className="h-4 w-4" strokeWidth={1.5} />
              </button>
            </div>
            {sidebarContent}
          </div>
          <div
            className="flex-1 bg-black/40"
            onClick={() => {
              setMobileOpen(false);
              menuBtnRef.current?.focus();
            }}
            aria-hidden="true"
          />
        </div>
      ) : null}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex min-h-12 items-center justify-between gap-2 border-b border-border bg-surface px-3 pt-[env(safe-area-inset-top)] sm:px-4">
          <div className="flex min-w-0 items-center gap-2 sm:gap-3">
            <button
              ref={menuBtnRef}
              type="button"
              onClick={() => setMobileOpen((o) => !o)}
              className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-control border border-border text-text-secondary lg:hidden"
              aria-label="Toggle navigation menu"
              aria-expanded={mobileOpen}
            >
              {mobileOpen ? (
                <X className="h-4 w-4" strokeWidth={1.5} />
              ) : (
                <Menu className="h-4 w-4" strokeWidth={1.5} />
              )}
            </button>

            {projects.length > 0 ? (
              <label className="flex items-center gap-2 text-[13px]">
                <span className="sr-only">Switch project</span>
                <select
                  aria-label="Switch project"
                  value={projectId || ""}
                  onChange={(e) => {
                    if (e.target.value) router.push(`/projects/${e.target.value}`);
                  }}
                  className="min-h-[44px] sm:min-h-[32px] max-w-[165px] sm:max-w-[220px] rounded-control border border-border bg-surface px-2.5 text-[16px] sm:text-[13px] text-text"
                >
                  <option value="" disabled>
                    Select a project...
                  </option>
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}
          </div>

          <div className="flex items-center gap-2">
            <CommandPalette activeProjectId={projectId} isAdmin={user.role === "admin"} />
            <button
              type="button"
              onClick={toggleTheme}
              className="inline-flex h-11 w-11 items-center justify-center rounded-control border border-border bg-surface text-text-secondary hover:bg-surface-subtle hover:text-text sm:h-8 sm:w-8"
              aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
            >
              {theme === "dark" ? (
                <Sun className="h-4 w-4" strokeWidth={1.5} />
              ) : (
                <Moon className="h-4 w-4" strokeWidth={1.5} />
              )}
            </button>
          </div>
        </header>

        <main
          id="main-content"
          tabIndex={-1}
          className="mx-auto w-full max-w-7xl flex-1 px-4 py-4 pb-[max(1rem,env(safe-area-inset-bottom))] sm:p-6"
        >
          {children}
        </main>
      </div>
    </div>
  );
}
