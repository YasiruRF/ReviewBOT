"use client";

import { useEffect, useState } from "react";
import { apiFetch, OverviewStats } from "@/lib/api";

export default function OverviewPage() {
  const [stats, setStats] = useState<OverviewStats | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<OverviewStats>("/api/v1/dashboard/overview")
      .then(setStats)
      .catch((e) => setError(e.message));
  }, []);

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Overview</h1>
        <p className="text-sm text-zinc-400 mt-1">
          Installed repositories, recent automated reviews, and BYOK token usage.
        </p>
      </div>

      {error && (
        <div className="rounded-md border border-amber-800 bg-amber-950/40 p-4 text-sm text-amber-200">
          {error} — Configure your API credentials in{" "}
          <a href="/settings" className="underline font-medium">
            Settings
          </a>
          .
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard label="Installed Repositories" value={stats?.installed_repositories ?? 0} />
        <StatCard label="Active AI Providers" value={stats?.active_providers ?? 0} />
        <StatCard label="Total Reviews" value={stats?.total_reviews ?? 0} />
        <StatCard
          label="Total Tokens Used"
          value={(stats?.total_tokens_used ?? 0).toLocaleString()}
        />
      </div>

      <section className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-5">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-zinc-400 mb-4">
          Severity Distribution
        </h2>
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 text-center">
          {(["critical", "high", "medium", "low", "informational"] as const).map((sev) => (
            <div key={sev} className="rounded-md border border-zinc-800 bg-zinc-950 p-3">
              <div className="text-xs uppercase text-zinc-400">{sev}</div>
              <div className="text-xl font-semibold mt-1">
                {stats?.severity_distribution?.[sev] ?? 0}
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-5">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-zinc-400 mb-4">
          Recent Reviews
        </h2>
        {!stats || stats.recent_reviews.length === 0 ? (
          <p className="text-sm text-zinc-500">No review sessions recorded yet.</p>
        ) : (
          <div className="divide-y divide-zinc-800">
            {stats.recent_reviews.map((rev) => (
              <div key={rev.id} className="py-3 flex items-center justify-between gap-4">
                <div>
                  <div className="text-sm font-medium text-zinc-100">
                    {rev.repo_full_name} #{rev.pr_number}{" "}
                    <span className="text-zinc-400 font-normal">— {rev.pr_title}</span>
                  </div>
                  <div className="text-xs text-zinc-500 mt-0.5">
                    {rev.model_used} &middot; {rev.commit_sha.slice(0, 7)} &middot;{" "}
                    {rev.findings.length} finding(s) &middot; {rev.total_tokens} tokens
                  </div>
                </div>
                <span className="rounded px-2 py-0.5 text-xs font-medium bg-zinc-800 text-zinc-300">
                  {rev.review_status}
                </span>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function StatCard({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-4">
      <div className="text-xs text-zinc-400">{label}</div>
      <div className="text-2xl font-semibold mt-1 text-zinc-100">{value}</div>
    </div>
  );
}
