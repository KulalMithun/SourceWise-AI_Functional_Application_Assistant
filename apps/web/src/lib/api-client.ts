import type { paths } from "./api-schema";

export type ApiPaths = paths;

export const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

export class ApiProblemError extends Error {
  status: number;
  title: string;
  detail: string;
  requestId?: string;
  errors?: Array<{ loc: string[]; msg: string }>;

  constructor(params: {
    status: number;
    title: string;
    detail: string;
    requestId?: string;
    errors?: Array<{ loc: string[]; msg: string }>;
  }) {
    super(params.detail);
    this.status = params.status;
    this.title = params.title;
    this.detail = params.detail;
    this.requestId = params.requestId;
    this.errors = params.errors;
  }
}

export function getCookieValue(name: string): string | null {
  if (typeof document === "undefined") return null;
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = document.cookie.match(new RegExp(`(?:^|; )${escaped}=([^;]*)`));
  return match && match[1] ? decodeURIComponent(match[1]) : null;
}

let refreshPromise: Promise<boolean> | null = null;

async function tryRefreshSession(): Promise<boolean> {
  if (refreshPromise) return refreshPromise;
  refreshPromise = (async () => {
    try {
      const csrf = getCookieValue("sw_csrf_token");
      const headers: Record<string, string> = {};
      if (csrf) headers["X-CSRF-Token"] = csrf;
      const resp = await fetch(`${API_BASE_URL}/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers,
      });
      return resp.ok;
    } catch {
      return false;
    } finally {
      refreshPromise = null;
    }
  })();
  return refreshPromise;
}

export async function apiRequest<T>(
  path: string,
  init: RequestInit & { skipAuthRefresh?: boolean } = {}
): Promise<T> {
  const method = (init.method || "GET").toUpperCase();
  const headers = new Headers(init.headers || {});
  if (!headers.has("Content-Type") && init.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    const csrf = getCookieValue("sw_csrf_token");
    if (csrf && !headers.has("X-CSRF-Token")) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    method,
    headers,
    credentials: "include",
  });

  if (
    response.status === 401 &&
    !init.skipAuthRefresh &&
    !path.startsWith("/auth/login") &&
    !path.startsWith("/auth/refresh")
  ) {
    const refreshed = await tryRefreshSession();
    if (refreshed) {
      return apiRequest<T>(path, { ...init, skipAuthRefresh: true });
    }
  }

  if (!response.ok) {
    let payload: Record<string, unknown> = {};
    try {
      payload = (await response.json()) as Record<string, unknown>;
    } catch {
      payload = {};
    }
    throw new ApiProblemError({
      status: response.status,
      title: String(payload.title || response.statusText || "Request Error"),
      detail: String(payload.detail || `Request failed with status ${response.status}.`),
      requestId: typeof payload.request_id === "string" ? payload.request_id : undefined,
      errors: Array.isArray(payload.errors)
        ? (payload.errors as Array<{ loc: string[]; msg: string }>)
        : undefined,
    });
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export interface UserSummary {
  id: string;
  organization_id: string;
  email: string;
  full_name: string;
  role: "admin" | "member" | "viewer";
  is_active: boolean;
  last_login_at?: string | null;
  created_at: string;
}

export interface ProjectItem {
  id: string;
  organization_id: string;
  name: string;
  slug: string;
  provider: "github" | "gitlab";
  repo_url: string;
  gitlab_base_url?: string | null;
  default_branch: string;
  analyzed_commit_sha?: string | null;
  analyzed_at?: string | null;
  status: string;
  module_count: number;
  rule_count: number;
  commits_behind?: number | null;
  embedding_provider?: string | null;
  embedding_model?: string | null;
  embedding_dimensions?: number | null;
  needs_reindex?: boolean;
  reindex_reason?: string | null;
  llm_configured?: boolean;
  active_llm_provider?: string | null;
  active_llm_model?: string | null;
  brief_json?: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
}

export interface LLMWorkspaceStatus {
  configured: boolean;
  source: string;
  config_name: string;
  provider: string;
  bulk_model: string;
  answer_model: string;
  embedding_provider: string;
  embedding_model: string;
  embedding_dimensions: number;
}

export interface Paginated<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}
