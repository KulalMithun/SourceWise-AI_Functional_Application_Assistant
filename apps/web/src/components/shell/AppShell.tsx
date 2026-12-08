"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  BookOpen,
  Check,
  ChevronDown,
  FileText,
  FolderKanban,
  GitBranch,
  LogOut,
  Menu,
  MessageSquare,
  Moon,
  Palette,
  Search,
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
  const [switcherOpen, setSwitcherOpen] = useState(false);
  const [projectSearch, setProjectSearch] = useState("");
  const drawerRef = useRef<HTMLDivElement | null>(null);
  const menuBtnRef = useRef<HTMLButtonElement | null>(null);
  const switcherRef = useRef<HTMLDivElement | null>(null);
  const switcherSearchRef = useRef<HTMLInputElement | null>(null);

  const { data: projectsData } = useQuery({
    queryKey: ["projects-nav"],
    queryFn: () => apiRequest<Paginated<ProjectItem>>("/projects?limit=50"),
    enabled: Boolean(user),
  });

  useEffect(() => {
    setMobileOpen(false);
    setSwitcherOpen(false);
    setProjectSearch("");
  }, [pathname]);

  useEffect(() => {
    if (!switcherOpen) {
      setProjectSearch("");
      return;
    }
    window.setTimeout(() => switcherSearchRef.current?.focus(), 0);
    const onMouseDown = (e: MouseEvent) => {
      if (switcherRef.current && !switcherRef.current.contains(e.target as Node)) {
        setSwitcherOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSwitcherOpen(false);
    };
    document.addEventListener("mousedown", onMouseDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onMouseDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [switcherOpen]);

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
  const q = projectSearch.trim().toLowerCase();
  const filteredProjects = q
    ? projects.filter(
        (p) => p.name.toLowerCase().includes(q) || p.repo_url.toLowerCase().includes(q)
      )
    : projects;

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
    <div className="flex h-full flex-col justify-between overflow-hidden">
      <div className="min-h-0 flex-1 space-y-6 overflow-y-auto p-4">
        <div className="flex items-center justify-between px-2">
          <Link
            href="/projects"
            className="flex items-center gap-2 text-[16px] font-semibold tracking-tight text-text"
          >
            <span
              className="inline-flex h-6 w-6 items-center justify-center rounded-control bg-accent-solid text-[12px] font-bold text-white"
              aria-hidden="true"
            >
              S
            </span>
            <span>SourceWise</span>
          </Link>
          <span className="rounded-full border border-border bg-surface-subtle px-2 py-0.5 text-[11px] font-medium text-text-muted">
            v1
          </span>
        </div>

        <nav aria-label="Workspace navigation" className="space-y-1">
          <p className="px-2.5 pb-1 text-[11px] font-semibold uppercase tracking-wider text-text-muted">
            Workspace
          </p>
          <Link
            href="/projects"
            onClick={() => setMobileOpen(false)}
            className={cn(
              "flex items-center gap-2.5 rounded-control px-2.5 py-2 text-[14px] font-medium transition-colors duration-[var(--motion-fast)]",
              pathname === "/projects"
                ? "bg-accent-wash text-accent shadow-elev-1"
                : "text-text-secondary hover:bg-surface-subtle hover:text-text"
            )}
          >
            <FolderKanban className="h-[18px] w-[18px]" strokeWidth={1.75} />
            Projects
          </Link>
          {user.role === "admin" ? (
            <Link
              href="/admin"
              onClick={() => setMobileOpen(false)}
              className={cn(
                "flex items-center gap-2.5 rounded-control px-2.5 py-2 text-[14px] font-medium transition-colors duration-[var(--motion-fast)]",
                pathname.startsWith("/admin")
                  ? "bg-accent-wash text-accent shadow-elev-1"
                  : "text-text-secondary hover:bg-surface-subtle hover:text-text"
              )}
            >
              <Shield className="h-[18px] w-[18px]" strokeWidth={1.75} />
              Admin & Access
            </Link>
          ) : null}
          <Link
            href="/settings"
            onClick={() => setMobileOpen(false)}
            className={cn(
              "flex items-center gap-2.5 rounded-control px-2.5 py-2 text-[14px] font-medium transition-colors duration-[var(--motion-fast)]",
              pathname.startsWith("/settings")
                ? "bg-accent-wash text-accent shadow-elev-1"
                : "text-text-secondary hover:bg-surface-subtle hover:text-text"
            )}
          >
            <Settings className="h-[18px] w-[18px]" strokeWidth={1.75} />
            Settings
          </Link>
          <Link
            href="/design-system"
            onClick={() => setMobileOpen(false)}
            className={cn(
              "flex items-center gap-2.5 rounded-control px-2.5 py-2 text-[14px] font-medium transition-colors duration-[var(--motion-fast)]",
              pathname.startsWith("/design-system")
                ? "bg-accent-wash text-accent shadow-elev-1"
                : "text-text-secondary hover:bg-surface-subtle hover:text-text"
            )}
          >
            <Palette className="h-[18px] w-[18px]" strokeWidth={1.75} />
            Design System
          </Link>
        </nav>

        {projectNav.length > 0 ? (
          <nav aria-label="Active project navigation" className="space-y-1">
            <div className="flex items-center justify-between gap-2 px-2.5 pb-1">
              <p className="truncate text-[11px] font-semibold uppercase tracking-wider text-text-muted">
                {activeProject?.name || "Project"}
              </p>
              {activeProject ? (
                <span
                  className={cn(
                    "h-2 w-2 shrink-0 rounded-full",
                    activeProject.status === "ready"
                      ? "bg-success"
                      : activeProject.status === "failed"
                        ? "bg-danger"
                        : "bg-info sw-pulse-dot"
                  )}
                  title={`Project status: ${activeProject.status}`}
                />
              ) : null}
            </div>
            {projectNav.map((item) => {
              const Icon = item.icon;
              const active = pathname === item.href;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setMobileOpen(false)}
                  className={cn(
                    "flex items-center gap-2.5 rounded-control px-2.5 py-2 text-[14px] font-medium transition-colors duration-[var(--motion-fast)]",
                    active
                      ? "bg-accent-wash text-accent shadow-elev-1"
                      : "text-text-secondary hover:bg-surface-subtle hover:text-text"
                  )}
                >
                  <Icon className="h-[18px] w-[18px]" strokeWidth={1.75} />
                  {item.label}
                </Link>
              );
            })}
          </nav>
        ) : null}
      </div>

      <div className="shrink-0 border-t border-border bg-surface p-4 pt-3.5">
        <div className="flex items-center gap-2.5 px-2 pb-2.5">
          <span
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-border bg-accent-wash text-[12px] font-semibold uppercase text-accent"
            aria-hidden="true"
          >
            {user.full_name
              .split(/\s+/)
              .slice(0, 2)
              .map((part) => part[0] || "")
              .join("") || "U"}
          </span>
          <div className="min-w-0">
            <p className="truncate text-[14px] font-medium text-text">{user.full_name}</p>
            <p className="truncate text-[12px] text-text-muted">
              {user.email} · {user.role}
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={async () => {
            await logout();
            router.replace("/login");
          }}
          className="flex w-full items-center gap-2 rounded-control px-2.5 py-2 text-[14px] font-medium text-text-secondary transition-colors duration-[var(--motion-fast)] hover:bg-surface-subtle hover:text-text"
        >
          <LogOut className="h-[18px] w-[18px]" strokeWidth={1.75} />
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

      {/* Desktop Sidebar pinned to viewport height so Sign out stays visible while scrolling */}
      <aside className="sticky top-0 hidden h-[100dvh] w-[272px] shrink-0 border-r border-border bg-surface lg:flex lg:flex-col">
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
        <header className="sticky top-0 z-30 flex min-h-16 items-center justify-between gap-3 border-b border-border bg-surface px-4 pt-[env(safe-area-inset-top)] shadow-elev-1 sm:px-6 lg:px-8">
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
                <X className="h-[18px] w-[18px]" strokeWidth={1.75} />
              ) : (
                <Menu className="h-[18px] w-[18px]" strokeWidth={1.75} />
              )}
            </button>

            {projects.length > 0 ? (
              <div className="flex min-w-0 items-center gap-2">
                <div ref={switcherRef} className="relative">
                  <button
                    type="button"
                    aria-haspopup="listbox"
                    aria-expanded={switcherOpen}
                    onClick={() => setSwitcherOpen((o) => !o)}
                    className="inline-flex min-h-[44px] sm:min-h-[36px] [@media(pointer:coarse)]:min-h-[44px] w-[195px] sm:w-[240px] items-center justify-between gap-2 rounded-control border border-border bg-surface px-3 text-[14px] sm:text-[13px] font-medium text-text shadow-elev-1 transition-colors duration-[var(--motion-fast)] hover:border-border-strong hover:bg-surface-subtle/60"
                  >
                    <span className="truncate">
                      <span className="sr-only">Switch project: </span>
                      {activeProject ? activeProject.name : "Select a project..."}
                    </span>
                    <ChevronDown
                      className={cn(
                        "h-4 w-4 shrink-0 text-text-muted transition-transform duration-[var(--motion-fast)]",
                        switcherOpen ? "rotate-180" : ""
                      )}
                      strokeWidth={1.75}
                    />
                  </button>

                  {switcherOpen ? (
                    <div
                      role="listbox"
                      aria-label="Available projects"
                      className="sw-accordion-body absolute left-0 top-full z-50 mt-1.5 w-[260px] sm:w-[300px] rounded-panel border border-border bg-surface p-1.5 shadow-elev-3"
                    >
                      <div className="mb-1.5 px-1 pt-0.5">
                        <div className="relative flex items-center">
                          <Search
                            className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-text-muted"
                            strokeWidth={1.75}
                          />
                          <input
                            ref={switcherSearchRef}
                            type="search"
                            value={projectSearch}
                            onChange={(e) => setProjectSearch(e.target.value)}
                            placeholder="Search projects..."
                            aria-label="Search projects"
                            className="min-h-[36px] w-full rounded-control border border-border bg-surface-subtle/60 pl-8 pr-2.5 text-[13px] text-text placeholder:text-text-muted focus:border-accent focus:bg-surface"
                          />
                        </div>
                      </div>
                      <div className="max-h-[260px] space-y-0.5 overflow-y-auto">
                        {filteredProjects.length === 0 ? (
                          <p className="px-2.5 py-2 text-[13px] text-text-muted">
                            No matching projects
                          </p>
                        ) : (
                          filteredProjects.map((p) => {
                            const isSelected = p.id === projectId;
                            return (
                              <button
                                key={p.id}
                                type="button"
                                role="option"
                                aria-selected={isSelected}
                                onClick={() => {
                                  setSwitcherOpen(false);
                                  router.push(`/projects/${p.id}`);
                                }}
                                className={cn(
                                  "flex min-h-[40px] [@media(pointer:coarse)]:min-h-[44px] w-full items-center justify-between gap-2 rounded-control px-2.5 py-1.5 text-left text-[14px] transition-colors duration-[var(--motion-fast)]",
                                  isSelected
                                    ? "bg-accent-wash font-semibold text-accent"
                                    : "text-text hover:bg-surface-subtle"
                                )}
                              >
                                <span className="flex min-w-0 items-center gap-2">
                                  <span
                                    className={cn(
                                      "h-2 w-2 shrink-0 rounded-full",
                                      p.status === "ready"
                                        ? "bg-success"
                                        : p.status === "failed"
                                          ? "bg-danger"
                                          : "bg-info"
                                    )}
                                    aria-hidden="true"
                                  />
                                  <span className="truncate">{p.name}</span>
                                </span>
                                {isSelected ? (
                                  <Check className="h-4 w-4 shrink-0 text-accent" strokeWidth={2} />
                                ) : null}
                              </button>
                            );
                          })
                        )}
                      </div>
                    </div>
                  ) : null}
                </div>

                {activeProject ? (
                  <span className="hidden items-center gap-1.5 rounded-full border border-border bg-surface-subtle px-2.5 py-0.5 text-[12px] text-text-secondary md:inline-flex">
                    <span
                      className={cn(
                        "h-2 w-2 rounded-full",
                        activeProject.status === "ready"
                          ? "bg-success"
                          : activeProject.status === "failed"
                            ? "bg-danger"
                            : "bg-info sw-pulse-dot"
                      )}
                      aria-hidden="true"
                    />
                    <span className="capitalize">{activeProject.status}</span>
                  </span>
                ) : null}
              </div>
            ) : (
              <span className="text-[13px] font-medium text-text-secondary">
                Functional Application Assistant
              </span>
            )}
          </div>

          <div className="flex items-center gap-2">
            <CommandPalette activeProjectId={projectId} isAdmin={user.role === "admin"} />
            <button
              type="button"
              onClick={toggleTheme}
              className="inline-flex h-11 w-11 items-center justify-center rounded-control border border-border bg-surface text-text-secondary shadow-elev-1 transition-colors duration-[var(--motion-fast)] hover:bg-surface-subtle hover:text-text sm:h-9 sm:w-9 [@media(pointer:coarse)]:h-11 [@media(pointer:coarse)]:w-11"
              aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
            >
              {theme === "dark" ? (
                <Sun className="h-[18px] w-[18px]" strokeWidth={1.75} />
              ) : (
                <Moon className="h-[18px] w-[18px]" strokeWidth={1.75} />
              )}
            </button>
            <button
              type="button"
              onClick={async () => {
                await logout();
                router.replace("/login");
              }}
              aria-label="Sign out of session"
              className="inline-flex h-11 w-11 items-center justify-center rounded-control border border-border bg-surface text-text-secondary shadow-elev-1 transition-colors duration-[var(--motion-fast)] hover:bg-surface-subtle hover:text-text lg:hidden"
            >
              <LogOut className="h-[18px] w-[18px]" strokeWidth={1.75} />
            </button>
          </div>
        </header>

        <main
          id="main-content"
          tabIndex={-1}
          className="mx-auto w-full max-w-[1280px] flex-1 px-6 py-6 pb-[max(1.5rem,env(safe-area-inset-bottom))] lg:px-8"
        >
          <div key={pathname} className="sw-page-enter">
            {children}
          </div>
        </main>
      </div>
    </div>
  );
}
