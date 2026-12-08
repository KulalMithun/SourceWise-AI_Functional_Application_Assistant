import { API_BASE_URL } from "./api-client";

export interface AppVersionInfo {
  app_version: string;
  git_commit: string;
  build_date: string;
  schema_revision?: string | null;
}

const DEFAULT_VERSION: AppVersionInfo = {
  app_version: process.env.NEXT_PUBLIC_APP_VERSION || "0.1.0",
  git_commit: process.env.NEXT_PUBLIC_GIT_COMMIT || "unknown",
  build_date: "",
  schema_revision: null,
};

let cachedVersion: AppVersionInfo | null = null;
let inflight: Promise<AppVersionInfo> | null = null;

export async function fetchVersionInfo(): Promise<AppVersionInfo> {
  if (cachedVersion) return cachedVersion;
  if (inflight) return inflight;
  inflight = fetch(`${API_BASE_URL}/version`, { cache: "no-store" })
    .then(async (res) => {
      if (!res.ok) return DEFAULT_VERSION;
      const parsed = (await res.json()) as AppVersionInfo;
      cachedVersion = parsed;
      return parsed;
    })
    .catch(() => DEFAULT_VERSION)
    .finally(() => {
      inflight = null;
    });
  return inflight;
}

export function getCachedVersionInfo(): AppVersionInfo {
  return cachedVersion || DEFAULT_VERSION;
}

function detectBrowserName(): string {
  if (typeof navigator === "undefined") return "unknown";
  const ua = navigator.userAgent;
  if (ua.includes("Edg/")) return "Edge";
  if (ua.includes("Firefox/")) return "Firefox";
  if (ua.includes("Chrome/") && !ua.includes("Edg/")) return "Chrome";
  if (ua.includes("Safari/") && !ua.includes("Chrome/")) return "Safari";
  return "Browser";
}

export function buildBugReportUrl(params: {
  requestId?: string | null;
  version?: AppVersionInfo;
}): string {
  const repoBase = (
    process.env.NEXT_PUBLIC_GITHUB_REPO_URL || "https://github.com/sourcewise/sourcewise"
  ).replace(/\/$/, "");
  const info = params.version || getCachedVersionInfo();
  const reqId = params.requestId || "unavailable";
  const query = new URLSearchParams({
    template: "bug_report.yml",
    app_version_commit: `${info.app_version} (${info.git_commit})`,
    browser_version: detectBrowserName(),
    actual_result: `Request ID: ${reqId}\n\nDescribe what happened here.`,
  });
  return `${repoBase}/issues/new?${query.toString()}`;
}
