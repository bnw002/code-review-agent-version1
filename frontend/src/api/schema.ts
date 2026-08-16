// Hand-written types matching `app/models/dto/*.py` exactly (field names,
// optionality) — a full `openapi-typescript`-generated `schema.ts` is
// deferred pending a running backend to point the generator at in CI
// (`npm run generate-client`'s target, SPEC §26.3/CRA-P6-01); these types
// are kept in sync manually for now and are what `client.ts` uses.

export interface Repository {
  id: string;
  owner: string;
  name: string;
  default_branch: string;
  installation_id: string;
  status: string;
  languages: string[];
  created_at: string;
}

export interface PullRequest {
  number: number;
  title: string;
  author: string;
  // Head branch — null when the source (MCP-primary path, an external
  // server this codebase doesn't control) didn't supply it. Powers the
  // repository selector's branch filter.
  branch: string | null;
}

export interface RepositoryStats {
  findings_by_category: Record<string, number>;
  acceptance_rate: number | null;
  window_days: number;
}

export interface RepositoryConfig {
  enabled_engines: string[];
  confidence_thresholds: Record<string, number>;
  suppressions: string[];
  custom_rules: Record<string, unknown>[];
}

export interface GlobalSettings {
  llm: { provider: string; model: string };
  github: { connected: boolean };
  notifications_enabled: boolean;
}

export interface ReviewProgress {
  stage: string;
  completed_engines: number;
  total_engines: number;
}

export interface ReviewStatus {
  review_id: string;
  status: string;
  progress: ReviewProgress;
  findings_count: number;
  started_at: string;
  completed_at: string | null;
}

export interface ReviewSummary {
  review_id: string;
  status: string;
  target: string;
  findings_count: number;
  repository: string;
  started_at: string;
}

export interface ReviewList {
  items: ReviewSummary[];
  page: number;
  page_size: number;
  total: number;
}

export interface Finding {
  finding_id: string;
  severity: string;
  category: string;
  message: string;
  file: string;
  line_start: number;
  line_end: number;
  confidence: number;
  suggested_patch: string | null;
  status: string;
}

export interface FindingList {
  items: Finding[];
  total: number;
}

export interface ReviewTrigger {
  review_id: string;
  status: string;
  created_at: string;
  status_url: string;
}

export interface FeedbackResult {
  feedback_id: string;
  finding_id: string;
  action: string;
  recorded_at: string;
}