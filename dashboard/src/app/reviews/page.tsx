"use client";

import { useEffect, useState } from "react";
import { apiFetch, ReviewSessionItem } from "@/lib/api";

const SEV_STYLE: Record<string, string> = {
  critical: "bg-red-950 text-red-300 border-red-800",
  high: "bg-orange-950 text-orange-300 border-orange-800",
  medium: "bg-amber-950 text-amber-300 border-amber-800",
  low: "bg-sky-950 text-sky-300 border-sky-800",
  informational: "bg-zinc-900 text-zinc-300 border-zinc-700",
};

export default function ReviewsPage() {
  const [reviews, setReviews] = useState<ReviewSessionItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<ReviewSessionItem[]>("/api/v1/reviews")
      .then(setReviews)
      .catch((e) => setError(e.message));
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Review History</h1>
        <p className="text-sm text-zinc-400 mt-1">
          Inspect past Pull Request reviews, findings, token consumption, and execution timing.
        </p>
      </div>

      {error && (
        <div className="rounded-md border border-amber-800 bg-amber-950/40 p-3 text-sm text-amber-200">
          {error}
        </div>
      )}

      {reviews.length === 0 ? (
        <div className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-6 text-sm text-zinc-500">
          No review sessions recorded yet.
        </div>
      ) : (
        <div className="space-y-4">
          {reviews.map((rev) => (
            <div key={rev.id} className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="font-semibold text-zinc-100">
                    {rev.repo_full_name} #{rev.pr_number}
                  </span>{" "}
                  <span className="text-zinc-400 text-sm">{rev.pr_title}</span>
                </div>
                <div className="flex items-center gap-2 text-xs text-zinc-400 font-mono">
                  <span>{rev.model_used}</span>
                  <span>&middot;</span>
                  <span>{rev.total_tokens} tok</span>
                  <span>&middot;</span>
                  <span>{rev.execution_duration_ms} ms</span>
                  <span className="rounded bg-zinc-800 px-2 py-0.5 text-zinc-200">
                    {rev.review_status}
                  </span>
                </div>
              </div>

              {rev.findings.length > 0 && (
                <div className="space-y-2 pt-2 border-t border-zinc-800">
                  {rev.findings.map((f) => (
                    <div key={f.id} className="rounded border border-zinc-800 bg-zinc-950 p-3 text-sm">
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span
                            className={`rounded border px-1.5 py-0.5 text-[11px] uppercase font-medium ${
                              SEV_STYLE[f.severity] || SEV_STYLE.informational
                            }`}
                          >
                            {f.severity}
                          </span>
                          <span className="font-medium text-zinc-100">{f.title}</span>
                          <span className="text-xs text-zinc-500">({f.category})</span>
                        </div>
                        <span className="text-xs font-mono text-zinc-400">
                          {f.file_path}:{f.line_number}
                        </span>
                      </div>
                      <p className="text-xs text-zinc-300 mt-1.5">{f.description}</p>
                      {f.suggestion && (
                        <p className="text-xs text-zinc-400 mt-1">
                          <strong className="text-zinc-300">Suggestion:</strong> {f.suggestion}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
