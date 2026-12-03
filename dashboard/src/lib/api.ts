export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";

export interface ProviderItem {
  id: number;
  name: string;
  provider_type: string;
  default_model: string;
  base_url: string | null;
  key_hint: string;
  is_active: boolean;
  created_at: string;
}

export interface RepositoryItem {
  id: number;
  github_repo_id: number;
  installation_id: number;
  full_name: string;
  default_branch: string;
  is_active: boolean;
  provider_id: number | null;
  created_at: string;
}

export interface InstallationItem {
  id: number;
  github_installation_id: number;
  account_login: string;
  account_type: string;
  status: string;
  default_provider_id: number | null;
  created_at: string;
}

export interface FindingItem {
  id: number;
  category: string;
  severity: "critical" | "high" | "medium" | "low" | "informational";
  title: string;
  description: string;
  suggestion: string;
  file_path: string;
  line_number: number;
  confidence: number;
  status: string;
  posted_inline: boolean;
}

export interface ReviewSessionItem {
  id: number;
  repo_full_name: string;
  pr_number: number;
  pr_title: string;
  commit_sha: string;
  is_incremental: boolean;
  provider_type: string;
  model_used: string;
  review_status: string;
  summary_text: string | null;
  error_message: string | null;
  total_tokens: number;
  execution_duration_ms: number;
  created_at: string;
  findings: FindingItem[];
}

export interface OverviewStats {
  installed_repositories: number;
  active_providers: number;
  total_reviews: number;
  total_findings: number;
  total_tokens_used: number;
  severity_distribution: Record<string, number>;
  recent_reviews: ReviewSessionItem[];
}

function getAuthHeaders(): Record<string, string> {
  if (typeof window === "undefined") return {};
  const jwt = window.localStorage.getItem("reviewbot_jwt");
  const apiKey = window.localStorage.getItem("reviewbot_admin_key");
  if (jwt) return { Authorization: `Bearer ${jwt}` };
  if (apiKey) return { "X-API-Key": apiKey };
  return {};
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...getAuthHeaders(),
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    const errBody = await res.json().catch(() => ({}));
    throw new Error(errBody.detail || `Request failed (${res.status})`);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}
