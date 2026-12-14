/**
 * API types. These mirror the backend Pydantic models in backend/src/scout/schemas.py
 * and the dict shapes built in backend/api/runs.py. The API returns plain dicts for
 * these routes (not response_model classes), so the types are written by hand here,
 * in one file, and checked by the e2e test against the real server.
 */

export type RunStatus = "running" | "paused" | "done" | "error";
export type OutlookLabel = "Favourable" | "Competitive" | "Hard to fill";
export type Confidence = "High" | "Medium" | "Low";
type InsightCategory = "demand" | "compensation" | "skills" | "competition";

export interface SearchPlan {
  title_variants: string[];
  where: string;
  location_variants: string[];
  country: string;
  max_days_old: number;
  target_postings: number;
  include_keywords: string[];
  exclude_keywords: string[];
  title_only: boolean;
  distance_km: number | null;
  rationale: string;
}

export type Pause =
  { type: "clarify"; questions: string[]; round: number } | { type: "approve_plan"; plan: SearchPlan };

export interface Counters {
  fetched: number;
  unique: number;
  relevant: number;
  batches_done: number;
  batches_total: number;
}

interface EventBase {
  id: number;
  ts?: string;
}
export type RunEvent = EventBase &
  (
    | { type: "node_start"; node: string; label: string }
    | { type: "node_end"; node: string; label: string; summary: string; duration_ms: number; paused: boolean }
    | {
        type: "progress";
        message: string;
        error?: boolean;
        retry?: number;
        max_retries?: number;
        batches_total?: number;
      }
    | ({ type: "counters" } & Counters)
    | { type: "interrupt"; pause: Pause }
    | { type: "brief_ready"; outlook: OutlookLabel; summary: string }
    | { type: "error"; message: string; recoverable: boolean; node?: string }
    | { type: "done" }
  );

export interface QA {
  question: string;
  answer: string;
  round: number;
}

interface ParsedRequest {
  role: string;
  location: string;
  country_code: string | null;
  location_scope: string;
  seniority: string;
  work_mode: string;
  currency: string | null;
  notes: string | null;
}

interface SalaryStats {
  currency: string;
  period: string;
  n_disclosed: number;
  n_predicted_excluded: number;
  n_outliers_dropped: number;
  disclosure_share: number;
  sufficient: boolean;
  median: number | null;
  p25: number | null;
  p75: number | null;
  min: number | null;
  max: number | null;
  n_period_converted: number;
  source_currency?: string | null;
  fx_rate?: number | null;
  notes: string[];
  values: number[];
}

interface MarketStats {
  total_fetched: number;
  total_unique: number;
  relevant_count: number;
  adzuna_total_count: number | null;
  recency: {
    share_7d: number;
    share_14d: number;
    share_30d: number;
    newest: string | null;
    oldest: string | null;
  };
  top_employers: { name: string; count: number }[];
  distinct_employers: number;
  top_employer_share: number;
  salary: SalaryStats | null;
  work_mode_split: Record<string, number>;
}

interface SkillCount {
  skill: string;
  posting_count: number;
  share: number;
  variants_merged: string[];
}

export interface Insight {
  text: string;
  category: InsightCategory;
  confidence: Confidence;
  postings_behind: number;
  confidence_reason: string;
  evidence_posting_ids: string[];
}

export interface MarketBrief {
  request: ParsedRequest;
  summary: string;
  insights: Insight[];
  recommendations: {
    job_title: string;
    salary_band: {
      low: number | null;
      high: number | null;
      currency: string;
      period: string;
      basis: string;
    } | null;
    lead_skills: string[];
    jd_tips: string[];
    next_steps: string[];
  };
  hiring_outlook: { label: OutlookLabel; reason: string };
  stats: MarketStats;
  top_skills: SkillCount[];
  run_notes: {
    questions_and_answers: QA[];
    postings_fetched: number;
    postings_unique: number;
    postings_relevant: number;
    postings_analysed: number;
    batches_run: number;
    fetch_attempts: number;
    broadening_steps: string[];
    assumptions: string[];
    errors: string[];
    model_used: string;
    data_source: string;
    generated_at: string;
  };
}

interface Posting {
  id: string;
  title: string;
  company: string;
  location: string;
  created: string | null;
  salary_min: number | null;
  salary_max: number | null;
  salary_is_predicted: boolean;
  url: string;
  category: string | null;
}

export interface Snapshot {
  thread_id: string;
  status: RunStatus;
  error: string | null;
  raw_request: string | null;
  plan_approval: boolean;
  interrupt: Pause | null;
  counters: Counters;
  visited: string[];
  clarifications: QA[];
  broaden_log: string[];
  brief: MarketBrief | null;
  postings: Posting[];
  last_event_id: number;
}

export interface Health {
  ok: boolean;
  llm_configured: boolean;
  adzuna_configured: boolean;
  model: string;
  problems: string[];
}

export interface RunCreateBody {
  request: string;
  seniority?: string | null;
  work_mode?: string | null;
  currency?: string | null;
  plan_approval?: boolean;
  user_id?: string;
}

/** The compiled LangGraph (GET /api/graph): conditional edges are routing decisions. */
export interface GraphJson {
  nodes: { id: string; label: string }[];
  edges: { source: string; target: string; conditional: boolean; label: string | null }[];
}
