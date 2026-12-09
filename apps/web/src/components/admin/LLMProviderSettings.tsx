"use client";

import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  Cpu,
  ExternalLink,
  KeyRound,
  Plus,
  ShieldAlert,
  Trash2,
  Zap,
} from "lucide-react";
import { ApiProblemError, apiRequest, type ProjectItem } from "@/lib/api-client";
import { Badge, StatusBadge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Panel, PanelHeader } from "@/components/ui/Card";
import { SelectMenu } from "@/components/ui/SelectMenu";
import { EmptyState, LoadingSkeleton } from "@/components/ui/StatePanels";

interface ProviderPreset {
  id: string;
  name: string;
  adapter_kind: string;
  base_url: string;
  key_help_url: string;
  default_bulk_model: string;
  default_answer_model: string;
  default_embedding_model?: string | null;
  requires_api_key: boolean;
  is_local: boolean;
  free_tier_note: string;
}

interface ModelCapabilityItem {
  model_id: string;
  context_window: number;
  supports_tools: boolean;
  supports_json_mode: boolean;
  supports_streaming: boolean;
  input_price_per_million: number;
  output_price_per_million: number;
  rpm_limit: number;
  tpm_limit: number;
}

interface PresetsResponse {
  last_verified: string;
  allow_local_llm: boolean;
  presets: ProviderPreset[];
  default_capabilities: ModelCapabilityItem[];
}

interface ProviderConfigItem {
  id: string;
  organization_id: string;
  project_id?: string | null;
  name: string;
  preset: string;
  base_url?: string | null;
  api_key_last4?: string | null;
  bulk_model: string;
  answer_model: string;
  embedding_provider: string;
  embedding_model: string;
  embedding_dimensions: number;
  embedding_base_url?: string | null;
  embedding_api_key_last4?: string | null;
  fallback_preset?: string | null;
  fallback_base_url?: string | null;
  fallback_api_key_last4?: string | null;
  fallback_model?: string | null;
  capabilities_json?: Record<string, Partial<ModelCapabilityItem>> | null;
  is_active: boolean;
  is_default: boolean;
  last_tested_at?: string | null;
  last_test_status?: string | null;
  last_test_latency_ms?: number | null;
}

interface TestConnectionResult {
  ok: boolean;
  provider: string;
  model: string;
  latency_ms: number;
  supports_tools: boolean;
  supports_json_mode: boolean;
  message: string;
}

const EMBEDDING_OPTIONS = [
  { value: "local", label: "Local (local-code-384, zero API key)" },
  { value: "openai", label: "OpenAI Embeddings" },
  { value: "gemini", label: "Google Gemini Embeddings" },
  { value: "mistral", label: "Mistral Embeddings" },
  { value: "together", label: "Together Embeddings" },
  { value: "ollama", label: "Ollama Local Embeddings" },
  { value: "voyage", label: "Voyage Code Embeddings" },
  { value: "custom", label: "Custom OpenAI-Compatible Embeddings" },
];

const EMBEDDING_DEFAULTS: Record<string, { model: string; dims: number }> = {
  local: { model: "local-code-384", dims: 384 },
  openai: { model: "text-embedding-3-small", dims: 1536 },
  gemini: { model: "text-embedding-004", dims: 768 },
  mistral: { model: "mistral-embed", dims: 1024 },
  together: { model: "BAAI/bge-large-en-v1.5", dims: 1024 },
  ollama: { model: "nomic-embed-text", dims: 768 },
  voyage: { model: "voyage-code-3", dims: 1024 },
  custom: { model: "text-embedding-3-small", dims: 1536 },
};

export function LLMProviderSettings({ projects }: { projects: ProjectItem[] }) {
  const queryClient = useQueryClient();

  const presetsQuery = useQuery({
    queryKey: ["admin-llm-presets"],
    queryFn: () => apiRequest<PresetsResponse>("/admin/llm-presets"),
  });

  const configsQuery = useQuery({
    queryKey: ["admin-llm-providers"],
    queryFn: () => apiRequest<ProviderConfigItem[]>("/admin/llm-providers"),
  });

  const presetsById = useMemo(() => {
    const map: Record<string, ProviderPreset> = {};
    for (const p of presetsQuery.data?.presets || []) map[p.id] = p;
    return map;
  }, [presetsQuery.data]);

  const capsByModel = useMemo(() => {
    const map: Record<string, ModelCapabilityItem> = {};
    for (const c of presetsQuery.data?.default_capabilities || []) map[c.model_id] = c;
    return map;
  }, [presetsQuery.data]);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [name, setName] = useState("Groq Free Tier");
  const [preset, setPreset] = useState("groq");
  const [scopeProjectId, setScopeProjectId] = useState("");
  const [baseUrl, setBaseUrl] = useState("https://api.groq.com/openai/v1");
  const [apiKey, setApiKey] = useState("");
  const [bulkModel, setBulkModel] = useState("llama-3.1-8b-instant");
  const [answerModel, setAnswerModel] = useState("llama-3.3-70b-versatile");

  const [embeddingProvider, setEmbeddingProvider] = useState("local");
  const [embeddingModel, setEmbeddingModel] = useState("local-code-384");
  const [embeddingDims, setEmbeddingDims] = useState(384);
  const [embeddingBaseUrl, setEmbeddingBaseUrl] = useState("");
  const [embeddingApiKey, setEmbeddingApiKey] = useState("");

  const [fallbackPreset, setFallbackPreset] = useState("");
  const [fallbackModel, setFallbackModel] = useState("");
  const [fallbackBaseUrl, setFallbackBaseUrl] = useState("");
  const [fallbackApiKey, setFallbackApiKey] = useState("");

  const [capContext, setCapContext] = useState(131072);
  const [capTools, setCapTools] = useState(true);
  const [capJson, setCapJson] = useState(true);
  const [capStream, setCapStream] = useState(true);
  const [capInPrice, setCapInPrice] = useState(0.59);
  const [capOutPrice, setCapOutPrice] = useState(0.79);
  const [capRpm, setCapRpm] = useState(30);
  const [capTpm, setCapTpm] = useState(12000);

  const [formMsg, setFormMsg] = useState<string | null>(null);
  const [formErr, setFormErr] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<TestConnectionResult | null>(null);

  const activePreset = presetsById[preset];

  function applyCapabilityDefaults(modelId: string) {
    const c = capsByModel[modelId];
    if (c) {
      setCapContext(c.context_window);
      setCapTools(c.supports_tools);
      setCapJson(c.supports_json_mode);
      setCapStream(c.supports_streaming);
      setCapInPrice(c.input_price_per_million);
      setCapOutPrice(c.output_price_per_million);
      setCapRpm(c.rpm_limit);
      setCapTpm(c.tpm_limit);
    }
  }

  function handlePresetChange(nextId: string) {
    setPreset(nextId);
    const p = presetsById[nextId];
    if (p) {
      setName(p.name);
      setBaseUrl(p.base_url);
      setBulkModel(p.default_bulk_model);
      setAnswerModel(p.default_answer_model);
      applyCapabilityDefaults(p.default_answer_model);
    }
    setTestResult(null);
  }

  function handleEmbeddingProviderChange(nextEmb: string) {
    setEmbeddingProvider(nextEmb);
    const d = EMBEDDING_DEFAULTS[nextEmb];
    if (d) {
      setEmbeddingModel(d.model);
      setEmbeddingDims(d.dims);
    }
  }

  function loadForEdit(cfg: ProviderConfigItem) {
    setEditingId(cfg.id);
    setName(cfg.name);
    setPreset(cfg.preset);
    setScopeProjectId(cfg.project_id || "");
    setBaseUrl(cfg.base_url || presetsById[cfg.preset]?.base_url || "");
    setApiKey("");
    setBulkModel(cfg.bulk_model);
    setAnswerModel(cfg.answer_model);
    setEmbeddingProvider(cfg.embedding_provider);
    setEmbeddingModel(cfg.embedding_model);
    setEmbeddingDims(cfg.embedding_dimensions);
    setEmbeddingBaseUrl(cfg.embedding_base_url || "");
    setEmbeddingApiKey("");
    setFallbackPreset(cfg.fallback_preset || "");
    setFallbackModel(cfg.fallback_model || "");
    setFallbackBaseUrl(cfg.fallback_base_url || "");
    setFallbackApiKey("");

    const savedCap = cfg.capabilities_json?.[cfg.answer_model];
    const baseCap = capsByModel[cfg.answer_model];
    setCapContext(Number(savedCap?.context_window ?? baseCap?.context_window ?? 32768));
    setCapTools(Boolean(savedCap?.supports_tools ?? baseCap?.supports_tools ?? true));
    setCapJson(Boolean(savedCap?.supports_json_mode ?? baseCap?.supports_json_mode ?? true));
    setCapStream(Boolean(savedCap?.supports_streaming ?? baseCap?.supports_streaming ?? true));
    setCapInPrice(
      Number(savedCap?.input_price_per_million ?? baseCap?.input_price_per_million ?? 0)
    );
    setCapOutPrice(
      Number(savedCap?.output_price_per_million ?? baseCap?.output_price_per_million ?? 0)
    );
    setCapRpm(Number(savedCap?.rpm_limit ?? baseCap?.rpm_limit ?? 30));
    setCapTpm(Number(savedCap?.tpm_limit ?? baseCap?.tpm_limit ?? 12000));
    setFormErr(null);
    setFormMsg(null);
    setTestResult(null);
  }

  const saveMutation = useMutation({
    mutationFn: () => {
      const capabilitiesPayload = {
        [answerModel.trim()]: {
          context_window: Number(capContext),
          supports_tools: capTools,
          supports_json_mode: capJson,
          supports_streaming: capStream,
          input_price_per_million: Number(capInPrice),
          output_price_per_million: Number(capOutPrice),
          rpm_limit: Number(capRpm),
          tpm_limit: Number(capTpm),
        },
      };
      const body = {
        name: name.trim(),
        preset,
        project_id: scopeProjectId || null,
        base_url: baseUrl.trim() || null,
        api_key: apiKey.trim() || null,
        bulk_model: bulkModel.trim(),
        answer_model: answerModel.trim(),
        embedding_provider: embeddingProvider,
        embedding_model: embeddingModel.trim(),
        embedding_dimensions: Number(embeddingDims),
        embedding_base_url: embeddingBaseUrl.trim() || null,
        embedding_api_key: embeddingApiKey.trim() || null,
        fallback_preset: fallbackPreset || null,
        fallback_base_url: fallbackBaseUrl.trim() || null,
        fallback_api_key: fallbackApiKey.trim() || null,
        fallback_model: fallbackModel.trim() || null,
        capabilities: capabilitiesPayload,
        is_active: true,
        is_default: true,
      };
      if (editingId) {
        return apiRequest<ProviderConfigItem>(`/admin/llm-providers/${editingId}`, {
          method: "PATCH",
          body: JSON.stringify(body),
        });
      }
      return apiRequest<ProviderConfigItem>("/admin/llm-providers", {
        method: "POST",
        body: JSON.stringify(body),
      });
    },
    onSuccess: async () => {
      setFormErr(null);
      setFormMsg(editingId ? "Provider configuration updated." : "Provider configuration saved.");
      setApiKey("");
      setEmbeddingApiKey("");
      setFallbackApiKey("");
      setEditingId(null);
      await queryClient.invalidateQueries({ queryKey: ["admin-llm-providers"] });
      await queryClient.invalidateQueries({ queryKey: ["workspace-llm-status"] });
      await queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
    onError: (err) => {
      setFormMsg(null);
      setFormErr(err instanceof ApiProblemError ? err.detail : "Failed to save provider config.");
    },
  });

  const testDraftMutation = useMutation({
    mutationFn: () =>
      apiRequest<TestConnectionResult>("/admin/llm-providers/test-draft", {
        method: "POST",
        body: JSON.stringify({
          preset,
          base_url: baseUrl.trim() || null,
          api_key: apiKey.trim() || null,
          model: answerModel.trim(),
        }),
      }),
    onSuccess: (res) => {
      setFormErr(null);
      setTestResult(res);
    },
    onError: (err) => {
      setTestResult(null);
      setFormErr(err instanceof ApiProblemError ? err.detail : "Connection test failed.");
    },
  });

  const testSavedMutation = useMutation({
    mutationFn: (id: string) =>
      apiRequest<TestConnectionResult>(`/admin/llm-providers/${id}/test`, { method: "POST" }),
    onSuccess: async (res) => {
      setFormErr(null);
      setTestResult(res);
      await queryClient.invalidateQueries({ queryKey: ["admin-llm-providers"] });
    },
    onError: (err) => {
      setTestResult(null);
      setFormErr(err instanceof ApiProblemError ? err.detail : "Saved provider test failed.");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) =>
      apiRequest<void>(`/admin/llm-providers/${id}`, { method: "DELETE" }),
    onSuccess: async () => {
      if (editingId) setEditingId(null);
      await queryClient.invalidateQueries({ queryKey: ["admin-llm-providers"] });
      await queryClient.invalidateQueries({ queryKey: ["workspace-llm-status"] });
    },
  });

  const presetsList = presetsQuery.data?.presets || [];
  const savedConfigs = configsQuery.data || [];

  return (
    <Panel id="llm-providers">
      <PanelHeader
        title="AI Providers, Model Roles & Embeddings"
        description={`Configure Anthropic or OpenAI-compatible inference endpoints, model capabilities, and local/remote embeddings.${
          presetsQuery.data?.last_verified
            ? ` Presets verified ${presetsQuery.data.last_verified}.`
            : ""
        }`}
        actions={
          <Badge tone={presetsQuery.data?.allow_local_llm ? "success" : "neutral"}>
            {presetsQuery.data?.allow_local_llm ? "Local LLM enabled" : "HTTPS endpoints only"}
          </Badge>
        }
      />

      <div className="space-y-5 p-5">
        <div
          role="note"
          className="flex items-start gap-2.5 rounded-control border border-warning/40 bg-warning-bg/70 p-3 text-[13px] text-text"
        >
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-warning" strokeWidth={1.75} />
          <div>
            <p className="font-semibold">Code excerpts are sent to this provider.</p>
            <p className="mt-0.5 text-[12px] text-text-secondary">
              API keys are encrypted with MultiFernet at rest, never logged, and never returned in
              API responses (only the last 4 characters are shown). Custom URLs block private,
              loopback, link-local, and HTTP redirect targets unless{" "}
              <code className="font-mono">ALLOW_LOCAL_LLM=true</code> is enabled for Ollama.
            </p>
          </div>
        </div>

        {/* Saved Providers List or Helpful Empty State */}
        <div className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-[14px] font-semibold text-text">Configured Providers</h3>
            {editingId ? (
              <Button size="sm" variant="ghost" onClick={() => setEditingId(null)}>
                New provider
              </Button>
            ) : null}
          </div>

          {configsQuery.isLoading ? (
            <LoadingSkeleton rows={2} />
          ) : savedConfigs.length === 0 ? (
            <EmptyState
              title="No custom provider saved yet"
              description="Workspace falls back to instance environment variables until you add a provider below. Embeddings default to local (local-code-384) so a chat-only key works immediately."
            />
          ) : (
            <div className="grid gap-3 md:grid-cols-2">
              {savedConfigs.map((cfg) => (
                <div
                  key={cfg.id}
                  className="flex flex-col justify-between gap-3 rounded-panel border border-border bg-surface-subtle/50 p-4"
                >
                  <div className="space-y-1.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold text-text">{cfg.name}</span>
                        <Badge tone="accent">{cfg.preset}</Badge>
                        {cfg.is_default ? <Badge tone="success">Default</Badge> : null}
                        {cfg.last_test_status ? (
                          <StatusBadge
                            status={cfg.last_test_status === "ok" ? "ready" : "failed"}
                          />
                        ) : null}
                      </div>
                      <span className="font-mono text-[12px] text-text-muted">
                        {cfg.api_key_last4 ? `••••${cfg.api_key_last4}` : "No key"}
                      </span>
                    </div>
                    <p className="text-[12px] text-text-secondary">
                      Bulk: <code className="font-mono">{cfg.bulk_model}</code> · Answer:{" "}
                      <code className="font-mono">{cfg.answer_model}</code>
                    </p>
                    <p className="text-[12px] text-text-muted">
                      Embeddings:{" "}
                      <code className="font-mono">
                        {cfg.embedding_provider}:{cfg.embedding_model}
                      </code>{" "}
                      ({cfg.embedding_dimensions}d)
                      {typeof cfg.last_test_latency_ms === "number"
                        ? ` · Tested ${cfg.last_test_latency_ms} ms`
                        : ""}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 border-t border-border pt-2.5">
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={testSavedMutation.isPending}
                      onClick={() => testSavedMutation.mutate(cfg.id)}
                    >
                      <Zap className="h-3.5 w-3.5" strokeWidth={1.75} />
                      Test connection
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => loadForEdit(cfg)}>
                      Edit
                    </Button>
                    <Button
                      size="sm"
                      variant="danger"
                      onClick={() => deleteMutation.mutate(cfg.id)}
                    >
                      <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Add / Edit Provider Form */}
        <form
          autoComplete="off"
          onSubmit={(e) => {
            e.preventDefault();
            saveMutation.mutate();
          }}
          className="space-y-4 rounded-panel border border-border bg-surface p-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="flex items-center gap-2 text-[14px] font-semibold text-text">
              <Cpu className="h-4 w-4 text-accent" strokeWidth={1.75} />
              {editingId ? "Edit Provider Configuration" : "Add Provider Configuration"}
            </h3>
            {activePreset?.key_help_url ? (
              <a
                href={activePreset.key_help_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-[12px] font-medium text-accent hover:underline"
              >
                Get {activePreset.name} API key
                <ExternalLink className="h-3.5 w-3.5" strokeWidth={1.75} />
              </a>
            ) : null}
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            <div className="space-y-1">
              <label htmlFor="llm-preset" className="block text-[13px] font-medium text-text">
                Provider preset
              </label>
              <SelectMenu
                id="llm-preset"
                ariaLabel="Provider preset"
                value={preset}
                onChange={handlePresetChange}
                searchable
                searchPlaceholder="Search provider presets..."
                options={presetsList.map((p) => ({ value: p.id, label: p.name }))}
              />
            </div>

            <div className="space-y-1">
              <label htmlFor="llm-name" className="block text-[13px] font-medium text-text">
                Display label
              </label>
              <input
                id="llm-name"
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="min-h-[40px] w-full rounded-control border border-border bg-surface px-3 text-[14px]"
              />
            </div>

            <div className="space-y-1">
              <label htmlFor="llm-scope" className="block text-[13px] font-medium text-text">
                Scope
              </label>
              <SelectMenu
                id="llm-scope"
                ariaLabel="Provider scope"
                value={scopeProjectId}
                onChange={setScopeProjectId}
                options={[
                  { value: "", label: "Organization default (all projects)" },
                  ...projects.map((p) => ({ value: p.id, label: `Project: ${p.name}` })),
                ]}
              />
            </div>
          </div>

          {activePreset?.free_tier_note ? (
            <p className="text-[12px] text-text-secondary">
              Free tier &amp; limits: {activePreset.free_tier_note}
            </p>
          ) : null}

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <label htmlFor="llm-base-url" className="block text-[13px] font-medium text-text">
                Base URL
              </label>
              <input
                id="llm-base-url"
                type="url"
                value={baseUrl}
                onChange={(e) => setBaseUrl(e.target.value)}
                placeholder="https://api.groq.com/openai/v1"
                className="min-h-[40px] w-full rounded-control border border-border bg-surface px-3 font-mono text-[13px]"
              />
            </div>

            <div className="space-y-1">
              <label htmlFor="llm-api-key" className="block text-[13px] font-medium text-text">
                <span className="inline-flex items-center gap-1">
                  <KeyRound className="h-3.5 w-3.5 text-text-muted" strokeWidth={1.75} />
                  API key {editingId ? "(leave blank to keep existing)" : ""}
                </span>
              </label>
              <input
                id="llm-api-key"
                name="sw_provider_api_key"
                type="password"
                autoComplete="new-password"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder={
                  activePreset?.requires_api_key
                    ? "Encrypted at rest; never returned"
                    : "Optional for local Ollama"
                }
                className="min-h-[40px] w-full rounded-control border border-border bg-surface px-3 text-[14px]"
              />
            </div>
          </div>

          {/* Model Roles */}
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <label htmlFor="llm-bulk-model" className="block text-[13px] font-medium text-text">
                Bulk model (file summaries)
              </label>
              <input
                id="llm-bulk-model"
                type="text"
                required
                value={bulkModel}
                onChange={(e) => setBulkModel(e.target.value)}
                className="min-h-[40px] w-full rounded-control border border-border bg-surface px-3 font-mono text-[13px]"
              />
            </div>

            <div className="space-y-1">
              <label htmlFor="llm-answer-model" className="block text-[13px] font-medium text-text">
                Answer model (Q&amp;A and impact analysis)
              </label>
              <input
                id="llm-answer-model"
                type="text"
                required
                value={answerModel}
                onChange={(e) => {
                  setAnswerModel(e.target.value);
                  applyCapabilityDefaults(e.target.value);
                }}
                className="min-h-[40px] w-full rounded-control border border-border bg-surface px-3 font-mono text-[13px]"
              />
            </div>
          </div>

          {/* Embeddings Section */}
          <div className="space-y-3 rounded-control border border-border bg-surface-subtle/40 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-[13px] font-semibold text-text">Embedding Model</p>
              <span className="text-[12px] text-text-secondary">
                Defaults to local embeddings; changing model requires project re-index.
              </span>
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1">
                <label htmlFor="emb-provider" className="block text-[12px] font-medium">
                  Embedding provider
                </label>
                <SelectMenu
                  id="emb-provider"
                  ariaLabel="Embedding provider"
                  value={embeddingProvider}
                  onChange={handleEmbeddingProviderChange}
                  options={EMBEDDING_OPTIONS}
                />
              </div>
              <div className="space-y-1">
                <label htmlFor="emb-model" className="block text-[12px] font-medium">
                  Embedding model name
                </label>
                <input
                  id="emb-model"
                  type="text"
                  value={embeddingModel}
                  onChange={(e) => setEmbeddingModel(e.target.value)}
                  className="min-h-[40px] w-full rounded-control border border-border bg-surface px-3 font-mono text-[13px]"
                />
              </div>
              <div className="space-y-1">
                <label htmlFor="emb-dims" className="block text-[12px] font-medium">
                  Vector dimensions
                </label>
                <input
                  id="emb-dims"
                  type="number"
                  min={64}
                  max={3072}
                  value={embeddingDims}
                  onChange={(e) => setEmbeddingDims(Number(e.target.value))}
                  className="min-h-[40px] w-full rounded-control border border-border bg-surface px-3 tabular-nums text-[13px]"
                />
              </div>
            </div>
            {embeddingProvider !== "local" && embeddingProvider !== "fake" ? (
              <div className="grid gap-3 sm:grid-cols-2">
                <input
                  type="url"
                  value={embeddingBaseUrl}
                  onChange={(e) => setEmbeddingBaseUrl(e.target.value)}
                  placeholder="Optional embedding base URL (defaults to preset/primary)"
                  aria-label="Embedding base URL"
                  className="min-h-[40px] w-full rounded-control border border-border bg-surface px-3 font-mono text-[12px]"
                />
                <input
                  type="password"
                  autoComplete="new-password"
                  value={embeddingApiKey}
                  onChange={(e) => setEmbeddingApiKey(e.target.value)}
                  placeholder="Optional separate embedding API key"
                  aria-label="Embedding API key"
                  className="min-h-[40px] w-full rounded-control border border-border bg-surface px-3 text-[12px]"
                />
              </div>
            ) : null}
          </div>

          {/* Model Capabilities & Cost Table */}
          <div className="space-y-2 rounded-control border border-border bg-surface-subtle/30 p-3">
            <p className="text-[13px] font-semibold text-text">
              Capabilities &amp; Pricing ({answerModel})
            </p>
            <div className="grid gap-3 sm:grid-cols-4">
              <div className="space-y-1">
                <label htmlFor="cap-ctx" className="block text-[12px] text-text-muted">
                  Context window
                </label>
                <input
                  id="cap-ctx"
                  type="number"
                  min={2048}
                  value={capContext}
                  onChange={(e) => setCapContext(Number(e.target.value))}
                  className="min-h-[38px] w-full rounded-control border border-border bg-surface px-2.5 tabular-nums text-[13px]"
                />
              </div>
              <div className="space-y-1">
                <label htmlFor="cap-in" className="block text-[12px] text-text-muted">
                  Input $ / 1M tokens
                </label>
                <input
                  id="cap-in"
                  type="number"
                  step="0.01"
                  min={0}
                  value={capInPrice}
                  onChange={(e) => setCapInPrice(Number(e.target.value))}
                  className="min-h-[38px] w-full rounded-control border border-border bg-surface px-2.5 tabular-nums text-[13px]"
                />
              </div>
              <div className="space-y-1">
                <label htmlFor="cap-out" className="block text-[12px] text-text-muted">
                  Output $ / 1M tokens
                </label>
                <input
                  id="cap-out"
                  type="number"
                  step="0.01"
                  min={0}
                  value={capOutPrice}
                  onChange={(e) => setCapOutPrice(Number(e.target.value))}
                  className="min-h-[38px] w-full rounded-control border border-border bg-surface px-2.5 tabular-nums text-[13px]"
                />
              </div>
              <div className="space-y-1">
                <label htmlFor="cap-rpm" className="block text-[12px] text-text-muted">
                  RPM / TPM budget
                </label>
                <div className="flex gap-1.5">
                  <input
                    id="cap-rpm"
                    type="number"
                    min={1}
                    value={capRpm}
                    onChange={(e) => setCapRpm(Number(e.target.value))}
                    aria-label="Requests per minute"
                    className="min-h-[38px] w-1/2 rounded-control border border-border bg-surface px-2 tabular-nums text-[12px]"
                  />
                  <input
                    type="number"
                    min={100}
                    value={capTpm}
                    onChange={(e) => setCapTpm(Number(e.target.value))}
                    aria-label="Tokens per minute"
                    className="min-h-[38px] w-1/2 rounded-control border border-border bg-surface px-2 tabular-nums text-[12px]"
                  />
                </div>
              </div>
            </div>

            <div className="flex flex-wrap gap-4 pt-1 text-[13px] text-text">
              <label className="inline-flex min-h-[36px] items-center gap-2">
                <input
                  type="checkbox"
                  checked={capTools}
                  onChange={(e) => setCapTools(e.target.checked)}
                />
                Supports tool calling
              </label>
              <label className="inline-flex min-h-[36px] items-center gap-2">
                <input
                  type="checkbox"
                  checked={capJson}
                  onChange={(e) => setCapJson(e.target.checked)}
                />
                Supports JSON mode
              </label>
              <label className="inline-flex min-h-[36px] items-center gap-2">
                <input
                  type="checkbox"
                  checked={capStream}
                  onChange={(e) => setCapStream(e.target.checked)}
                />
                Supports streaming
              </label>
            </div>
          </div>

          {/* Optional Fallback */}
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="space-y-1">
              <label htmlFor="fb-preset" className="block text-[12px] font-medium text-text-muted">
                Optional fallback provider
              </label>
              <SelectMenu
                id="fb-preset"
                ariaLabel="Optional fallback provider"
                value={fallbackPreset}
                onChange={setFallbackPreset}
                options={[
                  { value: "", label: "None" },
                  ...presetsList.map((p) => ({ value: p.id, label: p.name })),
                ]}
              />
            </div>
            <div className="space-y-1">
              <label htmlFor="fb-model" className="block text-[12px] font-medium text-text-muted">
                Fallback model
              </label>
              <input
                id="fb-model"
                type="text"
                value={fallbackModel}
                onChange={(e) => setFallbackModel(e.target.value)}
                placeholder="e.g. llama-3.1-8b-instant"
                className="min-h-[40px] w-full rounded-control border border-border bg-surface px-3 font-mono text-[12px]"
              />
            </div>
            <div className="space-y-1">
              <label htmlFor="fb-key" className="block text-[12px] font-medium text-text-muted">
                Fallback API key (optional)
              </label>
              <input
                id="fb-key"
                type="password"
                autoComplete="new-password"
                value={fallbackApiKey}
                onChange={(e) => setFallbackApiKey(e.target.value)}
                placeholder="Reuses primary key if blank"
                className="min-h-[40px] w-full rounded-control border border-border bg-surface px-3 text-[12px]"
              />
            </div>
          </div>

          {formErr ? (
            <p role="alert" className="text-[13px] text-danger">
              {formErr}
            </p>
          ) : null}
          {formMsg ? (
            <p role="status" className="text-[13px] text-success">
              {formMsg}
            </p>
          ) : null}

          {testResult ? (
            <div
              role="status"
              className="flex flex-wrap items-center gap-2 rounded-control border border-success/30 bg-success-bg/60 p-3 text-[13px]"
            >
              <CheckCircle2 className="h-4 w-4 text-success" strokeWidth={1.75} />
              <span className="font-medium text-text">{testResult.message}</span>
              <Badge tone="neutral">{testResult.latency_ms} ms</Badge>
              <Badge tone={testResult.supports_tools ? "success" : "warning"}>
                Tools: {testResult.supports_tools ? "Yes" : "No (text fallback)"}
              </Badge>
              <Badge tone={testResult.supports_json_mode ? "success" : "warning"}>
                JSON mode: {testResult.supports_json_mode ? "Yes" : "No (Pydantic repair)"}
              </Badge>
            </div>
          ) : null}

          <div className="flex flex-wrap items-center gap-2 pt-1">
            <Button
              type="button"
              variant="secondary"
              disabled={testDraftMutation.isPending}
              onClick={() => testDraftMutation.mutate()}
            >
              <Zap className="h-4 w-4" strokeWidth={1.75} />
              {testDraftMutation.isPending ? "Testing..." : "Test connection"}
            </Button>
            <Button type="submit" variant="primary" disabled={saveMutation.isPending}>
              <Plus className="h-4 w-4" strokeWidth={1.75} />
              {saveMutation.isPending
                ? "Saving..."
                : editingId
                  ? "Update Provider"
                  : "Save Provider"}
            </Button>
          </div>
        </form>
      </div>
    </Panel>
  );
}
