"use client";

import { FormEvent, useEffect, useState } from "react";
import { apiFetch, ProviderItem } from "@/lib/api";

export default function ProvidersPage() {
  const [providers, setProviders] = useState<ProviderItem[]>([]);
  const [name, setName] = useState("NVIDIA NIM Primary");
  const [providerType, setProviderType] = useState("nvidia");
  const [apiKey, setApiKey] = useState("");
  const [defaultModel, setDefaultModel] = useState("meta/llama-3.1-70b-instruct");
  const [baseUrl, setBaseUrl] = useState("https://integrate.api.nvidia.com/v1");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    apiFetch<ProviderItem[]>("/api/v1/providers")
      .then((list) => {
        setProviders(list);
        setError(null);
      })
      .catch((e) => setError(e.message));
  };

  useEffect(load, []);

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    setStatusMsg(null);
    setError(null);
    try {
      await apiFetch("/api/v1/providers", {
        method: "POST",
        body: JSON.stringify({
          name,
          provider_type: providerType,
          api_key: apiKey,
          default_model: defaultModel,
          base_url: baseUrl || null,
        }),
      });
      setApiKey("");
      setStatusMsg("Provider saved with encrypted API key.");
      load();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to save provider");
    }
  }

  async function handleTest(id: number) {
    setStatusMsg("Testing provider connection...");
    setError(null);
    try {
      const res = await apiFetch<{ ok: boolean; models_available: number; model_found: boolean | null }>(
        `/api/v1/providers/${id}/test`,
        { method: "POST" }
      );
      setStatusMsg(
        `Connection OK (${res.models_available} models available${
          res.model_found === false ? "; configured model not in catalog list" : ""
        }).`
      );
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Connection test failed");
      setStatusMsg(null);
    }
  }

  async function handleDelete(id: number) {
    await apiFetch(`/api/v1/providers/${id}`, { method: "DELETE" });
    load();
  }

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">AI Providers (BYOK)</h1>
        <p className="text-sm text-zinc-400 mt-1">
          Supply your own AI provider API keys. Credentials are encrypted at rest and never exposed to the browser.
        </p>
      </div>

      {error && (
        <div className="rounded-md border border-red-800 bg-red-950/40 p-3 text-sm text-red-200">{error}</div>
      )}
      {statusMsg && (
        <div className="rounded-md border border-emerald-800 bg-emerald-950/40 p-3 text-sm text-emerald-200">
          {statusMsg}
        </div>
      )}

      <form
        onSubmit={handleCreate}
        className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-5 space-y-4"
      >
        <h2 className="text-sm font-semibold uppercase tracking-wider text-zinc-400">
          Add AI Provider
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <label className="block text-xs text-zinc-400">
            Display Name
            <input
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="mt-1 w-full rounded border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100"
            />
          </label>
          <label className="block text-xs text-zinc-400">
            Provider Type
            <select
              value={providerType}
              onChange={(e) => setProviderType(e.target.value)}
              className="mt-1 w-full rounded border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100"
            >
              <option value="nvidia">NVIDIA NIM / API Catalog</option>
            </select>
          </label>
          <label className="block text-xs text-zinc-400">
            API Key
            <input
              required
              type="password"
              placeholder="nvapi-..."
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              className="mt-1 w-full rounded border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 font-mono"
            />
          </label>
          <label className="block text-xs text-zinc-400">
            Default Model Identifier
            <input
              required
              placeholder="meta/llama-3.1-70b-instruct"
              value={defaultModel}
              onChange={(e) => setDefaultModel(e.target.value)}
              className="mt-1 w-full rounded border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 font-mono"
            />
          </label>
        </div>
        <label className="block text-xs text-zinc-400">
          Base URL (OpenAI-compatible)
          <input
            value={baseUrl}
            onChange={(e) => setBaseUrl(e.target.value)}
            className="mt-1 w-full rounded border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 font-mono"
          />
        </label>
        <button
          type="submit"
          className="rounded-md bg-zinc-100 px-4 py-2 text-sm font-medium text-zinc-950 hover:bg-zinc-200"
        >
          Save Provider
        </button>
      </form>

      <div className="space-y-3">
        {providers.map((p) => (
          <div
            key={p.id}
            className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-4 flex items-center justify-between gap-4"
          >
            <div>
              <div className="text-sm font-semibold text-zinc-100">
                {p.name}{" "}
                <span className="ml-2 rounded bg-zinc-800 px-2 py-0.5 text-xs font-normal text-zinc-300">
                  {p.provider_type}
                </span>
              </div>
              <div className="text-xs text-zinc-400 mt-1 font-mono">
                Model: {p.default_model} &middot; Key: {p.key_hint}
              </div>
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={() => handleTest(p.id)}
                className="rounded border border-zinc-700 px-3 py-1.5 text-xs text-zinc-200 hover:bg-zinc-800"
              >
                Test Connection
              </button>
              <button
                onClick={() => handleDelete(p.id)}
                className="rounded border border-red-900 px-3 py-1.5 text-xs text-red-300 hover:bg-red-950"
              >
                Remove
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
