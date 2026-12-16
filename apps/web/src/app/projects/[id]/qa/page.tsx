"use client";

import React, { useEffect, useState } from "react";
import { useParams, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  HelpCircle,
  Plus,
  Send,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  X,
} from "lucide-react";
import { API_BASE_URL, ApiProblemError, apiRequest, getCookieValue } from "@/lib/api-client";
import { AppShell } from "@/components/shell/AppShell";
import { ProviderNotConfiguredNotice } from "@/components/shell/WorkspaceNotices";
import { MermaidDiagram } from "@/components/evidence/MermaidDiagram";
import { ShikiCodeViewer } from "@/components/evidence/ShikiCodeViewer";
import { Badge, ConfidenceBadge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Panel } from "@/components/ui/Card";
import { EmptyState, ErrorState, LoadingSkeleton } from "@/components/ui/StatePanels";

interface Citation {
  file_path: string;
  symbol_name?: string | null;
  line_start: number;
  line_end: number;
  quoted_snippet: string;
  verified: boolean;
  permalink_url?: string | null;
}

interface StructuredAnswer {
  question_category: string;
  short_answer: string;
  step_by_step_flow: string[];
  mermaid_diagram?: string | null;
  rules_and_conditions: string[];
  citations: Citation[];
  confidence: string;
  what_dev_should_confirm: string[];
  is_not_enough_evidence: boolean;
  developer_questions?: string[];
  analyzed_commit_sha?: string | null;
  llm_provider?: string | null;
  llm_model?: string | null;
}

interface MessageItem {
  id: string;
  role: "user" | "assistant";
  content: string;
  structured_payload?: StructuredAnswer | null;
  confidence?: string | null;
  is_not_enough_evidence?: boolean;
}

interface ConversationSummary {
  id: string;
  title: string;
  updated_at: string;
}

interface FileContentResponse {
  path: string;
  language: string;
  content: string;
  commit_sha?: string | null;
}

export default function ProjectQAPage() {
  const params = useParams<{ id: string }>();
  const searchParams = useSearchParams();
  const projectId = params.id;
  const queryClient = useQueryClient();

  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const [streamingText, setStreamingText] = useState<string | null>(null);
  const [flashKey, setFlashKey] = useState(0);
  const [askError, setAskError] = useState<string | null>(null);
  const [devQuestionsByMsg, setDevQuestionsByMsg] = useState<Record<string, string[]>>({});
  const [feedbackByMsg, setFeedbackByMsg] = useState<Record<string, "up" | "down">>({});
  const [selectedCitation, setSelectedCitation] = useState<{
    filePath: string;
    lineStart: number;
    lineEnd: number;
    permalinkUrl?: string | null;
  } | null>(null);
  const [mobileSheetOpen, setMobileSheetOpen] = useState(false);

  useEffect(() => {
    if (!mobileSheetOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMobileSheetOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [mobileSheetOpen]);

  useEffect(() => {
    const f = searchParams.get("file");
    const l = Number(searchParams.get("line") || "1");
    if (f) {
      setSelectedCitation({ filePath: f, lineStart: l, lineEnd: l });
    }
  }, [searchParams]);

  const convsQuery = useQuery({
    queryKey: ["conversations", projectId],
    queryFn: () =>
      apiRequest<{ items: ConversationSummary[] }>(`/projects/${projectId}/conversations`),
  });

  useEffect(() => {
    const items = convsQuery.data?.items || [];
    if (!activeConvId && items[0]) {
      setActiveConvId(items[0].id);
    }
  }, [convsQuery.data, activeConvId]);

  const messagesQuery = useQuery({
    queryKey: ["messages", projectId, activeConvId],
    queryFn: () =>
      apiRequest<MessageItem[]>(`/projects/${projectId}/conversations/${activeConvId}/messages`),
    enabled: Boolean(activeConvId),
  });

  const fileQuery = useQuery({
    queryKey: ["source-file", projectId, selectedCitation?.filePath],
    queryFn: () =>
      apiRequest<FileContentResponse>(
        `/projects/${projectId}/files/content?path=${encodeURIComponent(
          selectedCitation?.filePath || ""
        )}`
      ),
    enabled: Boolean(selectedCitation?.filePath),
  });

  const createConvMutation = useMutation({
    mutationFn: () =>
      apiRequest<{ id: string }>(`/projects/${projectId}/conversations`, {
        method: "POST",
        body: JSON.stringify({ title: "New Functional Thread" }),
      }),
    onSuccess: async (res) => {
      await queryClient.invalidateQueries({ queryKey: ["conversations", projectId] });
      setActiveConvId(res.id);
    },
  });

  const deleteConvMutation = useMutation({
    mutationFn: (conversationId: string) =>
      apiRequest<void>(`/projects/${projectId}/conversations/${conversationId}`, {
        method: "DELETE",
      }),
    onSuccess: async (_, deletedId) => {
      if (activeConvId === deletedId) {
        const remaining = (convsQuery.data?.items || []).filter((c) => c.id !== deletedId);
        setActiveConvId(remaining[0]?.id ?? null);
      }
      await queryClient.invalidateQueries({ queryKey: ["conversations", projectId] });
      queryClient.removeQueries({ queryKey: ["messages", projectId, deletedId] });
    },
    onError: (err) => {
      setAskError(err instanceof Error ? err.message : "Failed to delete thread.");
    },
  });

  async function handleAsk(e: React.FormEvent) {
    e.preventDefault();
    const q = question.trim();
    if (q.length < 3) return;
    setAskError(null);

    let convId = activeConvId;
    try {
      if (!convId) {
        const created = await createConvMutation.mutateAsync();
        convId = created.id;
      }
      setStreamingText("");
      setQuestion("");
      const csrf = getCookieValue("sw_csrf_token");
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (csrf) headers["X-CSRF-Token"] = csrf;

      const resp = await fetch(
        `${API_BASE_URL}/projects/${projectId}/conversations/${convId}/ask/stream`,
        {
          method: "POST",
          credentials: "include",
          headers,
          body: JSON.stringify({ question: q }),
        }
      );

      if (!resp.ok || !resp.body) {
        const errBody = (await resp.json().catch(() => ({}))) as { detail?: string };
        throw new Error(errBody.detail || `Question failed (${resp.status}).`);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split("\n\n");
        buffer = events.pop() || "";
        for (const evt of events) {
          const line = evt.trim();
          if (!line.startsWith("data:")) continue;
          const payload = JSON.parse(line.slice(5).trim()) as {
            type: string;
            text?: string;
            answer?: StructuredAnswer;
          };
          if (payload.type === "delta" && payload.text) {
            setStreamingText((prev) => (prev || "") + payload.text);
          } else if (payload.type === "final" && payload.answer?.citations?.[0]) {
            const first = payload.answer.citations[0];
            setSelectedCitation({
              filePath: first.file_path,
              lineStart: first.line_start,
              lineEnd: first.line_end,
              permalinkUrl: first.permalink_url,
            });
          }
        }
      }
      setStreamingText(null);
      await queryClient.invalidateQueries({ queryKey: ["messages", projectId, convId] });
      await queryClient.invalidateQueries({ queryKey: ["conversations", projectId] });
    } catch (err) {
      setStreamingText(null);
      setAskError(err instanceof Error ? err.message : "Failed to answer question.");
    }
  }

  async function sendFeedback(messageId: string, rating: "up" | "down") {
    await apiRequest<void>(`/projects/${projectId}/messages/${messageId}/feedback`, {
      method: "POST",
      body: JSON.stringify({ rating }),
    });
    setFeedbackByMsg((prev) => ({ ...prev, [messageId]: rating }));
  }

  async function loadDevQuestions(messageId: string) {
    const res = await apiRequest<{ questions: string[] }>(
      `/projects/${projectId}/messages/${messageId}/dev-questions`,
      { method: "POST" }
    );
    setDevQuestionsByMsg((prev) => ({ ...prev, [messageId]: res.questions }));
  }

  return (
    <AppShell projectId={projectId}>
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-[20px] font-semibold text-text">Functional Q&A</h1>
            <p className="text-[13px] text-text-secondary">
              Ask business-language questions backed by verified code citations. Click any citation
              to inspect source lines.
            </p>
          </div>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => createConvMutation.mutate()}
            disabled={createConvMutation.isPending}
          >
            <Plus className="h-3.5 w-3.5" strokeWidth={1.5} />
            New thread
          </Button>
        </div>

        <ProviderNotConfiguredNotice />

        <div className="grid gap-4 lg:grid-cols-12">
          {/* Left: Thread selector + Conversation + Input */}
          <div className="flex flex-col gap-3 lg:col-span-7">
            {(convsQuery.data?.items || []).length > 0 ? (
              <div className="flex items-center gap-2 overflow-x-auto pb-1">
                {convsQuery.data?.items.map((c) => (
                  <div
                    key={c.id}
                    className={`inline-flex shrink-0 items-center gap-1 rounded-control border text-[12px] font-medium ${
                      c.id === activeConvId
                        ? "border-accent bg-accent-tint text-accent"
                        : "border-border bg-surface text-text-secondary hover:text-text"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => setActiveConvId(c.id)}
                      className="max-w-[260px] truncate px-2.5 py-1 text-left"
                      title={c.title}
                    >
                      {c.title}
                    </button>
                    <button
                      type="button"
                      aria-label={`Delete thread ${c.title}`}
                      title="Delete thread"
                      disabled={deleteConvMutation.isPending}
                      onClick={() => deleteConvMutation.mutate(c.id)}
                      className="mr-1 rounded p-1 text-text-muted hover:bg-danger-bg hover:text-danger disabled:opacity-50"
                    >
                      <Trash2 className="h-3 w-3" strokeWidth={1.5} />
                    </button>
                  </div>
                ))}
              </div>
            ) : null}

            <div className="space-y-3">
              {messagesQuery.isLoading ? (
                <LoadingSkeleton rows={3} />
              ) : messagesQuery.error ? (
                <ErrorState
                  detail={
                    messagesQuery.error instanceof ApiProblemError
                      ? messagesQuery.error.detail
                      : "Failed to load thread."
                  }
                  requestId={
                    messagesQuery.error instanceof ApiProblemError
                      ? messagesQuery.error.requestId
                      : null
                  }
                />
              ) : (messagesQuery.data || []).length === 0 && streamingText === null ? (
                <EmptyState
                  title="Ask a functional question"
                  description="Examples: 'What happens when a sales order is submitted?', 'Who can approve a purchase order?', or 'Can we allow partial shipment?'"
                />
              ) : (
                (messagesQuery.data || []).map((msg) => {
                  if (msg.role === "user") {
                    return (
                      <Panel key={msg.id} className="bg-surface-subtle/60 px-4 py-3">
                        <p className="text-[11px] font-semibold uppercase tracking-wide text-text-muted">
                          Question
                        </p>
                        <p className="mt-0.5 text-[14px] font-medium text-text">{msg.content}</p>
                      </Panel>
                    );
                  }
                  const ans = msg.structured_payload;
                  const devQs = devQuestionsByMsg[msg.id] || ans?.developer_questions || [];
                  return (
                    <Panel key={msg.id} className="space-y-4 p-4">
                      {ans?.is_not_enough_evidence ? (
                        <div
                          role="status"
                          className="rounded-control border border-warning/40 bg-warning-bg p-3 text-[13px]"
                        >
                          <div className="flex items-center gap-2 font-semibold text-warning">
                            <AlertTriangle className="h-4 w-4" strokeWidth={1.5} />
                            Not enough evidence in the analyzed codebase
                          </div>
                          <p className="mt-1 text-text-secondary">{msg.content}</p>
                        </div>
                      ) : (
                        <>
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex items-center gap-2">
                              <ConfidenceBadge confidence={ans?.confidence || "medium"} />
                              {ans?.analyzed_commit_sha ? (
                                <Badge tone="neutral">
                                  commit {ans.analyzed_commit_sha.slice(0, 7)}
                                </Badge>
                              ) : null}
                              {ans?.llm_provider && ans?.llm_model ? (
                                <Badge tone="neutral">
                                  {ans.llm_provider} · {ans.llm_model}
                                </Badge>
                              ) : null}
                            </div>
                            <div className="flex items-center gap-1">
                              <button
                                type="button"
                                aria-label="Mark answer helpful"
                                aria-pressed={feedbackByMsg[msg.id] === "up"}
                                onClick={() => void sendFeedback(msg.id, "up")}
                                className={`rounded-control border p-1.5 ${
                                  feedbackByMsg[msg.id] === "up"
                                    ? "border-success bg-success-bg text-success"
                                    : "border-border text-text-secondary hover:bg-surface-subtle hover:text-text"
                                }`}
                              >
                                <ThumbsUp className="h-3.5 w-3.5" strokeWidth={1.5} />
                              </button>
                              <button
                                type="button"
                                aria-label="Mark answer unhelpful"
                                aria-pressed={feedbackByMsg[msg.id] === "down"}
                                onClick={() => void sendFeedback(msg.id, "down")}
                                className={`rounded-control border p-1.5 ${
                                  feedbackByMsg[msg.id] === "down"
                                    ? "border-danger bg-danger-bg text-danger"
                                    : "border-border text-text-secondary hover:bg-surface-subtle hover:text-text"
                                }`}
                              >
                                <ThumbsDown className="h-3.5 w-3.5" strokeWidth={1.5} />
                              </button>
                            </div>
                          </div>

                          <p className="prose-measure text-[14px] leading-relaxed text-text">
                            {ans?.short_answer || msg.content}
                          </p>

                          {ans?.step_by_step_flow && ans.step_by_step_flow.length > 0 ? (
                            <div>
                              <h3 className="text-[13px] font-semibold text-text">
                                Step-by-step flow
                              </h3>
                              <ol className="mt-1 list-decimal space-y-1 pl-5 text-[13px] text-text-secondary">
                                {ans.step_by_step_flow.map((step, i) => (
                                  <li key={i}>{step}</li>
                                ))}
                              </ol>
                            </div>
                          ) : null}

                          {ans?.mermaid_diagram ? (
                            <MermaidDiagram chart={ans.mermaid_diagram} />
                          ) : null}

                          {ans?.rules_and_conditions && ans.rules_and_conditions.length > 0 ? (
                            <div>
                              <h3 className="text-[13px] font-semibold text-text">
                                Rules & conditions that apply
                              </h3>
                              <ul className="mt-1 list-disc space-y-1 pl-5 text-[13px] text-text-secondary">
                                {ans.rules_and_conditions.map((r, i) => (
                                  <li key={i}>{r}</li>
                                ))}
                              </ul>
                            </div>
                          ) : null}

                          {ans?.citations && ans.citations.length > 0 ? (
                            <div>
                              <h3 className="text-[13px] font-semibold text-text">
                                Verified evidence
                              </h3>
                              <div className="mt-1.5 flex flex-wrap gap-1.5">
                                {ans.citations.map((cit, i) => (
                                  <button
                                    key={`${cit.file_path}-${i}`}
                                    type="button"
                                    onClick={() => {
                                      setSelectedCitation({
                                        filePath: cit.file_path,
                                        lineStart: cit.line_start,
                                        lineEnd: cit.line_end,
                                        permalinkUrl: cit.permalink_url,
                                      });
                                      setFlashKey((k) => k + 1);
                                      setMobileSheetOpen(true);
                                    }}
                                    className="inline-flex min-h-[44px] sm:min-h-0 items-center rounded-control border border-border bg-surface-subtle px-2.5 py-1 font-mono text-[11px] text-accent hover:border-accent"
                                  >
                                    {cit.file_path}:L{cit.line_start}
                                    {cit.line_end !== cit.line_start ? `-${cit.line_end}` : ""}
                                  </button>
                                ))}
                              </div>
                            </div>
                          ) : null}
                        </>
                      )}

                      <div className="border-t border-border pt-3">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-[12px] font-medium text-text-secondary">
                            What a developer should confirm
                          </span>
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => void loadDevQuestions(msg.id)}
                          >
                            <HelpCircle className="h-3.5 w-3.5" strokeWidth={1.5} />
                            Generate questions for the developer
                          </Button>
                        </div>
                        {devQs.length > 0 ? (
                          <ul className="mt-1.5 list-disc space-y-1 pl-5 text-[12px] text-text-secondary">
                            {devQs.map((dq, i) => (
                              <li key={i}>{dq}</li>
                            ))}
                          </ul>
                        ) : null}
                      </div>
                    </Panel>
                  );
                })
              )}

              {streamingText !== null ? (
                <Panel className="space-y-3 p-4" aria-live="polite">
                  <ol
                    className="flex flex-wrap items-center gap-3 text-[12px]"
                    aria-label="Answer progress"
                  >
                    {[
                      { label: "Searching code", done: streamingText.length > 0 },
                      { label: "Tracing the flow", done: streamingText.length > 40 },
                      { label: "Checking evidence", done: streamingText.length > 140 },
                    ].map((step, idx) => {
                      const active =
                        !step.done &&
                        (idx === 0 ||
                          (idx === 1 && streamingText.length > 0) ||
                          (idx === 2 && streamingText.length > 40));
                      return (
                        <li key={step.label} className="inline-flex items-center gap-1.5">
                          <span
                            className={`h-2 w-2 rounded-full ${
                              step.done
                                ? "bg-success"
                                : active
                                  ? "bg-accent sw-pulse-dot"
                                  : "bg-border-strong"
                            }`}
                            aria-hidden="true"
                          />
                          <span
                            className={
                              step.done || active ? "font-medium text-text" : "text-text-muted"
                            }
                          >
                            {step.label}
                          </span>
                        </li>
                      );
                    })}
                  </ol>
                  <p className="text-[14px] leading-relaxed text-text">
                    {streamingText || "Searching repository symbols and workflows..."}
                    <span className="ml-0.5 inline-block h-4 w-1.5 bg-accent align-middle" />
                  </p>
                </Panel>
              ) : null}
            </div>

            {askError ? (
              <div
                role="alert"
                className="rounded-control border border-danger/30 bg-danger-bg p-3 text-[13px] text-danger"
              >
                {askError}
              </div>
            ) : null}

            <form
              onSubmit={handleAsk}
              className="sticky bottom-0 z-20 flex gap-2 bg-bg/95 py-2 pb-[max(0.5rem,env(safe-area-inset-bottom))]"
            >
              <label htmlFor="qa-question-input" className="sr-only">
                Ask a functional question
              </label>
              <input
                id="qa-question-input"
                type="text"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                onFocus={(e) => e.currentTarget.scrollIntoView({ block: "nearest" })}
                disabled={streamingText !== null}
                placeholder="Ask about a workflow, rule, permission, or support issue..."
                className="min-h-[44px] flex-1 rounded-control border border-border bg-surface px-3 text-[16px] text-text placeholder:text-text-muted md:h-10 md:min-h-0 md:text-[14px]"
              />
              <Button
                type="submit"
                variant="primary"
                disabled={streamingText !== null || question.trim().length < 3}
              >
                <Send className="h-4 w-4" strokeWidth={1.5} />
                Ask
              </Button>
            </form>
          </div>

          <div className="hidden h-[600px] lg:sticky lg:top-16 lg:col-span-5 lg:block">
            {!selectedCitation ? (
              <Panel className="flex h-full items-center justify-center p-6 text-center">
                <div>
                  <p className="text-[14px] font-medium text-text">Evidence Code Viewer</p>
                  <p className="mt-1 text-[13px] text-text-secondary">
                    Select any citation badge in an answer to inspect the exact source lines at the
                    analyzed commit.
                  </p>
                </div>
              </Panel>
            ) : fileQuery.isLoading ? (
              <LoadingSkeleton rows={6} />
            ) : fileQuery.error ? (
              <ErrorState
                detail={
                  fileQuery.error instanceof ApiProblemError
                    ? fileQuery.error.detail
                    : "Unable to load source file."
                }
                requestId={
                  fileQuery.error instanceof ApiProblemError ? fileQuery.error.requestId : null
                }
              />
            ) : fileQuery.data ? (
              <ShikiCodeViewer
                filePath={fileQuery.data.path}
                language={fileQuery.data.language}
                content={fileQuery.data.content}
                highlightStart={selectedCitation.lineStart}
                highlightEnd={selectedCitation.lineEnd}
                permalinkUrl={selectedCitation.permalinkUrl}
                highlightFlashKey={flashKey}
              />
            ) : null}
          </div>
        </div>

        {mobileSheetOpen && selectedCitation ? (
          <div
            className="fixed inset-0 z-50 flex flex-col justify-end bg-black/40 lg:hidden"
            role="dialog"
            aria-modal="true"
            aria-label="Evidence code viewer sheet"
            onClick={() => setMobileSheetOpen(false)}
          >
            <div
              className="flex h-[82dvh] flex-col rounded-t-panel border-t border-border bg-surface p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="mb-2 flex items-center justify-between gap-2">
                <span className="truncate font-mono text-[12px] font-semibold text-text">
                  Evidence: {selectedCitation.filePath}:L{selectedCitation.lineStart}
                </span>
                <button
                  type="button"
                  onClick={() => setMobileSheetOpen(false)}
                  className="inline-flex min-h-[44px] items-center gap-1 rounded-control border border-border px-3 text-[13px] font-medium text-text"
                >
                  <X className="h-4 w-4" strokeWidth={1.5} />
                  Close
                </button>
              </div>
              <div className="min-h-0 flex-1">
                {fileQuery.isLoading ? (
                  <LoadingSkeleton rows={4} />
                ) : fileQuery.error ? (
                  <ErrorState
                    detail={
                      fileQuery.error instanceof ApiProblemError
                        ? fileQuery.error.detail
                        : "Unable to load source file."
                    }
                    requestId={
                      fileQuery.error instanceof ApiProblemError ? fileQuery.error.requestId : null
                    }
                  />
                ) : fileQuery.data ? (
                  <ShikiCodeViewer
                    filePath={fileQuery.data.path}
                    language={fileQuery.data.language}
                    content={fileQuery.data.content}
                    highlightStart={selectedCitation.lineStart}
                    highlightEnd={selectedCitation.lineEnd}
                    permalinkUrl={selectedCitation.permalinkUrl}
                  />
                ) : null}
              </div>
            </div>
          </div>
        ) : null}
      </div>
    </AppShell>
  );
}
