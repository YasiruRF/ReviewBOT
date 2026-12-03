"use client";

import { FormEvent, useEffect, useState } from "react";
import { apiFetch, InstallationItem, ProviderItem } from "@/lib/api";

export default function SettingsPage() {
  const [adminKey, setAdminKey] = useState("");
  const [installations, setInstallations] = useState<InstallationItem[]>([]);
  const [providers, setProviders] = useState<ProviderItem[]>([]);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window !== "undefined") {
      setAdminKey(window.localStorage.getItem("reviewbot_admin_key") || "");
    }
    loadData();
  }, []);

  function loadData() {
    Promise.all([
      apiFetch<InstallationItem[]>("/api/v1/installations"),
      apiFetch<ProviderItem[]>("/api/v1/providers"),
    ])
      .then(([insts, provs]) => {
        setInstallations(insts);
        setProviders(provs);
      })
      .catch(() => {});
  }

  function saveAuth(e: FormEvent) {
    e.preventDefault();
    if (typeof window !== "undefined") {
      if (adminKey.trim()) {
        window.localStorage.setItem("reviewbot_admin_key", adminKey.trim());
      } else {
        window.localStorage.removeItem("reviewbot_admin_key");
      }
    }
    setSavedNotice("API authentication updated in browser session.");
    loadData();
  }

  async function bindInstallationProvider(instId: number, providerId: string) {
    await apiFetch(`/api/v1/installations/${instId}/provider`, {
      method: "PATCH",
      body: JSON.stringify({ default_provider_id: providerId ? Number(providerId) : null }),
    });
    loadData();
  }

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Settings</h1>
        <p className="text-sm text-zinc-400 mt-1">
          Authentication and GitHub App installation default providers.
        </p>
      </div>

      {savedNotice && (
        <div className="rounded-md border border-emerald-800 bg-emerald-950/40 p-3 text-sm text-emerald-200">
          {savedNotice}
        </div>
      )}

      <form onSubmit={saveAuth} className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-5 space-y-4">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-zinc-400">
          Backend API Authentication
        </h2>
        <label className="block text-xs text-zinc-400">
          Admin API Key (local/MVP)
          <input
            type="password"
            placeholder="Matches ADMIN_API_KEY in backend .env"
            value={adminKey}
            onChange={(e) => setAdminKey(e.target.value)}
            className="mt-1 w-full rounded border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 font-mono"
          />
        </label>
        <button
          type="submit"
          className="rounded-md bg-zinc-100 px-4 py-2 text-sm font-medium text-zinc-950 hover:bg-zinc-200"
        >
          Save Credentials
        </button>
      </form>

      <section className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-5 space-y-4">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-zinc-400">
          GitHub Installations
        </h2>
        {installations.length === 0 ? (
          <p className="text-sm text-zinc-500">No GitHub App installations found.</p>
        ) : (
          <div className="divide-y divide-zinc-800">
            {installations.map((inst) => (
              <div key={inst.id} className="py-3 flex items-center justify-between gap-4">
                <div>
                  <div className="text-sm font-medium text-zinc-100">{inst.account_login}</div>
                  <div className="text-xs text-zinc-400">
                    {inst.account_type} &middot; Installation #{inst.github_installation_id} &middot;{" "}
                    {inst.status}
                  </div>
                </div>
                <select
                  className="rounded border border-zinc-700 bg-zinc-950 px-2 py-1 text-xs text-zinc-200"
                  value={inst.default_provider_id ?? ""}
                  onChange={(e) => bindInstallationProvider(inst.id, e.target.value)}
                >
                  <option value="">No Default Provider</option>
                  {providers.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} ({p.default_model})
                    </option>
                  ))}
                </select>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
