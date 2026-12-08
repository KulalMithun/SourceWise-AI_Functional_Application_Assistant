import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatRelativeTime(isoDate: string | null | undefined): string {
  if (!isoDate) return "Not yet analyzed";
  const date = new Date(isoDate);
  if (Number.isNaN(date.getTime())) return "Unknown time";
  const diffSec = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));
  if (diffSec < 60) return "just now";
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDays = Math.floor(diffHr / 24);
  return `${diffDays}d ago`;
}

export function shortSha(sha: string | null | undefined): string {
  if (!sha) return "unindexed";
  if (sha === "fixture0001") return "local01";
  return sha.slice(0, 7);
}

export function formatMiddleTruncate(value: string, maxLength = 26): string {
  if (value.length <= maxLength) return value;
  const keepStart = Math.max(6, Math.floor((maxLength - 3) * 0.45));
  const keepEnd = Math.max(8, maxLength - 3 - keepStart);
  return `${value.slice(0, keepStart)}...${value.slice(-keepEnd)}`;
}
