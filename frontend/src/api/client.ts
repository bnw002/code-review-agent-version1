import type {
  FeedbackResult,
  Finding,
  FindingList,
  GlobalSettings,
  PullRequest,
  Repository,
  RepositoryConfig,
  RepositoryStats,
  ReviewList,
  ReviewStatus,
  ReviewTrigger,
} from "./schema";

const AUTH_TOKEN_STORAGE_KEY = "cra_auth_token";

// Minimal token store backed by localStorage — SPEC's OIDC/SSO login
// redirect flow (§19.2) is a separate, unbuilt piece of work; this is
// just where the token lands once that flow completes, and where every
// API/WebSocket call reads it from.
export function getAuthToken(): string | null {
  return localStorage.getItem(AUTH_TOKEN_STORAGE_KEY);
}

export function setAuthToken(token: string): void {
  localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, token);
}

export class ApiError extends Error {
  constructor(
    public status: number,
    public body: unknown,
  ) {
    super(`API request failed with status ${status}`);
  }
}

async function request<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const token = getAuthToken();
  const headers = new Headers(init.headers);
  headers.set("Content-Type", "application/json");
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(`/api/v1${path}`, { ...init, headers });
  if (!response.ok) {
    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      // Non-JSON error body (e.g. a plain-text 5xx from a proxy) — the
      // status code alone is still meaningful to the caller.
    }
    throw new ApiError(response.status, body);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

function query(params: Record<string, string | number | boolean | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) search.set(key, String(value));
  }
  const s = search.toString();
  return s ? `?${s}` : "";
}

export async function listRepositories(search?: string): Promise<Repository[]> {
  const data = await request<{ items: Repository[] }>(
    `/repositories${query({ search })}`,
  );
  return data.items;
}

export async function listBranches(repositoryId: string): Promise<string[]> {
  const data = await request<{ items: string[] }>(
    `/repositories/${repositoryId}/branches`,
  );
  return data.items;
}

export async function listPullRequests(
  repositoryId: string,
  state = "open",
): Promise<PullRequest[]> {
  const data = await request<{ items: PullRequest[] }>(
    `/repositories/${repositoryId}/pull-requests${query({ state })}`,
  );
  return data.items;
}

export async function getRepositoryStats(
  repositoryId: string,
  windowDays = 90,
): Promise<RepositoryStats> {
  return request<RepositoryStats>(
    `/repositories/${repositoryId}/stats${query({ window_days: windowDays })}`,
  );
}

export async function getRepositoryConfig(
  repositoryId: string,
): Promise<RepositoryConfig> {
  return request<RepositoryConfig>(`/repositories/${repositoryId}/config`);
}

export async function updateRepositoryConfig(
  repositoryId: string,
  payload: Partial<RepositoryConfig>,
): Promise<RepositoryConfig> {
  return request<RepositoryConfig>(`/repositories/${repositoryId}/config`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export async function getGlobalSettings(): Promise<GlobalSettings> {
  return request<GlobalSettings>("/settings");
}

export async function updateGlobalSettings(payload: {
  llm_provider?: string;
  llm_model?: string;
  notifications_enabled?: boolean;
}): Promise<GlobalSettings> {
  return request<GlobalSettings>("/settings", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export async function triggerReview(payload: {
  repository_id: string;
  target: Record<string, unknown>;
  incremental?: boolean;
}): Promise<ReviewTrigger> {
  return request<ReviewTrigger>("/reviews", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function getReviewStatus(reviewId: string): Promise<ReviewStatus> {
  return request<ReviewStatus>(`/reviews/${reviewId}`);
}

export async function listReviews(params: {
  repositoryId: string;
  branch?: string;
  status?: string;
  page?: number;
  pageSize?: number;
}): Promise<ReviewList> {
  return request<ReviewList>(
    `/reviews${query({
      repository_id: params.repositoryId,
      branch: params.branch,
      status: params.status,
      page: params.page,
      page_size: params.pageSize,
    })}`,
  );
}

export async function listReviewFindings(
  reviewId: string,
  filters: { severity?: string; category?: string; status?: string } = {},
): Promise<Finding[]> {
  const data = await request<FindingList>(
    `/reviews/${reviewId}/findings${query(filters)}`,
  );
  return data.items;
}

export async function getReviewReportMarkdown(reviewId: string): Promise<string> {
  const token = getAuthToken();
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`/api/v1/reviews/${reviewId}/report`, { headers });
  if (!response.ok) {
    throw new ApiError(response.status, await response.text());
  }
  return response.text();
}

/** Unified diff of changed hunks only for one file — re-fetched live
 * from GitHub on every call, not a persisted snapshot (Iteration 1 /
 * ADR-0001 item 4), so results reflect the PR's current state, not
 * necessarily what the review originally saw. */
export async function getReviewDiff(
  reviewId: string,
  filePath: string,
): Promise<string> {
  const token = getAuthToken();
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(
    `/api/v1/reviews/${reviewId}/files/${filePath}/diff`,
    { headers },
  );
  if (!response.ok) {
    throw new ApiError(response.status, await response.text());
  }
  return response.text();
}

export async function rerunReview(reviewId: string): Promise<ReviewTrigger> {
  return request<ReviewTrigger>(`/reviews/${reviewId}/rerun`, {
    method: "POST",
  });
}

export async function submitFeedback(
  findingId: string,
  payload: { action: "accept" | "reject" | "edit" | "mute"; note?: string },
): Promise<FeedbackResult> {
  return request<FeedbackResult>(`/findings/${findingId}/feedback`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}