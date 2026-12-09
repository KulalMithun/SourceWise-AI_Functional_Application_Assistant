"use client";

import React from "react";
import Link from "next/link";
import { AlertTriangle, Cpu, RefreshCw } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { apiRequest, type LLMWorkspaceStatus, type ProjectItem } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import { Panel } from "@/components/ui/Card";

export function ProviderNotConfiguredNotice() {
  const { user } = useAuth();
  const statusQuery = useQuery({
    queryKey: ["workspace-llm-status"],
    queryFn: () => apiRequest<LLMWorkspaceStatus>("/projects/llm-status"),
    enabled: Boolean(user),
    staleTime: 30_000,
  });

  if (!statusQuery.data || statusQuery.data.configured) {
    return null;
  }

  const isAdmin = user?.role === "admin";
  return (
    <Panel role="status" className="border-warning/40 bg-warning-bg/70 p-4 text-[13px] text-text">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-start gap-2.5">
          <Cpu className="mt-0.5 h-5 w-5 shrink-0 text-warning" strokeWidth={1.75} />
          <div>
            <p className="font-semibold text-text">No AI provider configured yet</p>
            <p className="mt-0.5 text-text-secondary">
              {isAdmin
                ? "Add an API key for Groq, OpenRouter, Gemini, Anthropic, or a local Ollama endpoint in Admin Settings before analyzing repositories or running Q&A."
                : "Ask a workspace administrator to configure an AI provider key before running ingestion or Q&A."}
            </p>
          </div>
        </div>
        {isAdmin ? (
          <Link
            href="/admin#llm-providers"
            className="inline-flex min-h-[40px] items-center rounded-control bg-accent-solid px-4 text-[13px] font-medium text-white shadow-elev-1 transition-colors hover:bg-accent-solid-hover"
          >
            Configure AI Provider
          </Link>
        ) : null}
      </div>
    </Panel>
  );
}

export function ReindexRequiredBanner({ project }: { project?: ProjectItem | null }) {
  if (!project || !project.needs_reindex) {
    return null;
  }
  return (
    <Panel role="status" className="border-warning/40 bg-warning-bg/70 p-4 text-[13px] text-text">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-start gap-2.5">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-warning" strokeWidth={1.75} />
          <div>
            <p className="font-semibold text-text">Embedding re-index required</p>
            <p className="mt-0.5 text-text-secondary">
              {project.reindex_reason ||
                "The configured embedding model changed. Re-index this repository so semantic search uses matching vectors."}
            </p>
          </div>
        </div>
        <Link
          href={`/projects/${project.id}/ingestion`}
          className="inline-flex min-h-[40px] items-center gap-1.5 rounded-control border border-border bg-surface px-3.5 text-[13px] font-medium text-text shadow-elev-1 hover:bg-surface-subtle"
        >
          <RefreshCw className="h-4 w-4" strokeWidth={1.75} />
          Go to Re-index
        </Link>
      </div>
    </Panel>
  );
}
