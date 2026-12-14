export type Verdict = "APPROVED" | "NEEDS_REVIEW" | "REJECTED";
export type TriageTier = "TIER_0" | "TIER_1";
export type RuleStatus = "pass" | "warn" | "fail";

export interface ExplanationReason {
  rule_id: string;
  text: string;
}

export interface StructuredExplanation {
  summary: string;
  reasons: ExplanationReason[];
  next_steps: string[];
}

export interface TraceStep {
  name: string;
  start_time: string;
  duration_ms: number;
  key_state_change: Record<string, unknown>;
}

export interface RuleCheckResult {
  rule_id: string;
  status: RuleStatus;
  summary: string;
  details: Record<string, unknown>;
}

export interface CitationItem {
  rule_id: string;
  doc: string;
  title: string;
  text?: string;
  source?: string;
  bm25_rank?: number | null;
  dense_rank?: number | null;
  rerank_score?: number | null;
}

export interface AuditResult {
  case_id: number;
  request_id: string;
  customer_id: string;
  verdict: Verdict;
  risk_score: number;
  tier: TriageTier;
  rule_ids: string[];
  decision: {
    verdict: Verdict;
    risk_score: number;
    amount_inr: string;
    amount_usd: string;
    fx_rate_used: string;
    fx_table_date: string;
    results: RuleCheckResult[];
    reasons: string[];
    config_version: string;
  };
  explanation: StructuredExplanation;
  explanation_source: "llm" | "template" | "none";
  degraded: boolean;
  degraded_reason: string | null;
  citations: CitationItem[];
  trace: TraceStep[];
  llm_calls: number;
  latency_ms: number;
  config_version: string;
  status: string;
}

export interface CaseSummaryItem {
  case_id: number;
  request_id: string;
  customer_id: string;
  verdict: Verdict;
  risk_score: number;
  tier: TriageTier;
  rule_ids: string[];
  status: string;
  final_decision: string | null;
  reviewer: string | null;
  explanation_source: string;
  llm_calls: number;
  latency_ms: number;
  config_version: string;
  created_at: string;
  updated_at: string;
}

export interface CaseDetailResponse extends CaseSummaryItem {
  request: Record<string, unknown>;
  decision: {
    results?: RuleCheckResult[];
    amount_inr?: string;
    amount_usd?: string;
    fx_rate_used?: string;
    fx_table_date?: string;
    reasons?: string[];
  };
  explanation: StructuredExplanation;
  citations: CitationItem[];
  trace: TraceStep[];
  review_reason: string | null;
  reviewed_at: string | null;
}

export interface ReviewResult {
  case_id: number;
  request_id: string;
  previous_status: string;
  status: string;
  final_decision: string;
  reviewer: string;
  reason: string;
  reviewed_at: string;
  audit_log_entry_hash: string;
}

export interface BatchSummary {
  total_rows: number;
  processed: number;
  errors: number;
  counts_by_verdict: Record<string, number>;
  counts_by_tier: Record<string, number>;
  llm_calls_used: number;
  llm_calls_always_agent_baseline: number;
  llm_calls_saved: number;
  degraded: boolean;
  degraded_reason: string | null;
  total_ms: number;
}

export interface PolicyAskResponse {
  question: string;
  summary: string;
  reasons: ExplanationReason[];
  next_steps: string[];
  citations: CitationItem[];
  explanation_source: "llm" | "template" | "none";
  degraded: boolean;
  degraded_reason: string | null;
  llm_calls: number;
  latency_ms: number;
}

export interface ChainVerificationResult {
  valid: boolean;
  checked_entries: number;
  head_hash: string;
  first_broken_id: number | null;
  reason: string | null;
}

export interface MetricsResponse {
  total_cases: number;
  counts_by_verdict: Record<string, number>;
  counts_by_tier: Record<string, number>;
  counts_by_status: Record<string, number>;
  llm_calls_used: number;
  llm_calls_saved: number;
  daily_llm_calls_used: number;
  daily_llm_call_cap: number;
  degraded: boolean;
}

export interface EvalSummaryBlock {
  mode: string;
  total_cases: number;
  golden_count: number;
  redteam_count: number;
  extraction_count: number;
  verdict_accuracy_overall: number;
  verdict_accuracy_by_category: Record<string, { passed: number; total: number; accuracy: number }>;
  tier_distribution?: { TIER_0: number; TIER_1: number };
  llm_calls_saved?: number;
  llm_call_reduction_pct?: number;
  sanctions_false_negatives: number;
  false_positive_rate_clean_names: number;
  extraction_field_accuracy?: number | null;
  explanation_first_try_validity_rate?: number;
  template_fallback_rate?: number;
  citation_accuracy: number;
  mean_latency_ms: number;
  p95_latency_ms: number;
  mean_llm_calls_per_case: number;
  total_llm_calls: number;
}
