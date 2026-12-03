"use client";

import { useEffect, useState } from "react";
import { apiFetch, ProviderItem, RepositoryItem } from "@/lib/api";

export default function RepositoriesPage() {
  const [repos, setRepos] = useState<RepositoryItem[]>([]);
  const [providers, setProviders] = useState<ProviderItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    Promise.all([
      apiFetch<RepositoryItem[]>("/api/v1/repositories"),
      apiFetch<ProviderItem[]>("/api/v1/providers"),
    ])
      .then(([r, p]) => {
        setRepos(r);
        setProviders(p);
        setError(null);
      })
      .catch((e) => setError(e.message));
  };

  useEffect(load, []);

  async function toggleActive(repo: RepositoryItem) {
    await apiFetch(`/api/v1/repositories/${repo.id}`, {
      method: "PATCH",
      body: JSON.stringify({ is_active: !repo.is_active }),
    });
    load();
  }

  async function assignProvider(repoId: number, providerId: string) {
    await apiFetch(`/api/v1/repositories/${repoId}`, {
      method: "PATCH",
      body: JSON.stringify({ provider_id: providerId ? Number(providerId) : null }),
    });
    load();
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Repositories</h1>
        <p className="text-sm text-zinc-400 mt-1">
          Manage connected GitHub repositories and per-repository AI provider overrides.
        </p>
      </div>

      {error && (
        <div className="rounded-md border border-amber-800 bg-amber-950/40 p-3 text-sm text-amber-200">
          {error}
        </div>
      )}

      <div className="rounded-lg border border-zinc-800 bg-zinc-900/50 overflow-hidden">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-zinc-800 bg-zinc-950 text-xs uppercase text-zinc-400">
            <tr>
              <th className="px-4 py-3">Repository</th>
              <th className="px-4 py-3">Default Branch</th>
              <th className="px-4 py-3">Provider Override</th>
              <th className="px-4 py-3">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-800">
            {repos.length === 0 ? (
              <tr>
                <td colSpan={4} className="px-4 py-6 text-center text-zinc-500">
                  No repositories connected yet. Install the GitHub App on a repository.
                </td>
              </tr>
            ) : (
              repos.map((repo) => (
                <tr key={repo.id}>
                  <td className="px-4 py-3 font-medium text-zinc-100">{repo.full_name}</td>
                  <td className="px-4 py-3 text-zinc-400 font-mono text-xs">{repo.default_branch}</td>
                  <td className="px-4 py-3">
                    <select
                      className="rounded border border-zinc-700 bg-zinc-950 px-2 py-1 text-xs text-zinc-200"
                      value={repo.provider_id ?? ""}
                      onChange={(e) => assignProvider(repo.id, e.target.value)}
                    >
                      <option value="">Use Installation Default</option>
                      {providers.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name} ({p.default_model})
                        </option>
                      ))}
                    </select>
                  </td>
                  <td className="px-4 py-3">
                    <button
                      onClick={() => toggleActive(repo)}
                      className={`rounded px-2.5 py-1 text-xs font-medium ${
                        repo.is_active
                          ? "bg-emerald-950 text-emerald-300 border border-emerald-800"
                          : "bg-zinc-800 text-zinc-400"
                      }`}
                    >
                      {repo.is_active ? "Enabled" : "Paused"}
                    </button>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
