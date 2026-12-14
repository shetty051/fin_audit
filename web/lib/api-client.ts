import type {
  AuditResult,
  BatchSummary,
  CaseDetailResponse,
  CaseSummaryItem,
  ChainVerificationResult,
  EvalSummaryBlock,
  MetricsResponse,
  PolicyAskResponse,
  ReviewResult,
} from "./types";

export class ApiClientError extends Error {
  status: number;
  errorCode: string;
  details: unknown;
  requestId?: string;

  constructor(
    status: number,
    errorCode: string,
    message: string,
    details: unknown = null,
    requestId?: string
  ) {
    super(message);
    this.status = status;
    this.errorCode = errorCode;
    this.details = details;
    this.requestId = requestId;
  }
}

export interface ApiConfig {
  baseUrl: string;
  apiKey: string;
}

async function apiFetch<T>(
  cfg: ApiConfig,
  path: string,
  init: RequestInit = {}
): Promise<T> {
  const url = `${cfg.baseUrl.replace(/\/+$/, "")}${path}`;
  const headers = new Headers(init.headers);
  if (cfg.apiKey.trim()) {
    headers.set("X-API-Key", cfg.apiKey.trim());
  }

  const response = await fetch(url, { ...init, headers });
  if (!response.ok) {
    let payload: Record<string, unknown> = {};
    try {
      payload = (await response.json()) as Record<string, unknown>;
    } catch {
      payload = { message: await response.text() };
    }
    throw new ApiClientError(
      response.status,
      String(payload.error_code ?? `HTTP_${response.status}`),
      String(payload.message ?? response.statusText),
      payload.details ?? null,
      typeof payload.request_id === "string" ? payload.request_id : undefined
    );
  }
  return (await response.json()) as T;
}

export function fetchHealth(baseUrl: string) {
  return apiFetch<{ status: string; version: string }>({ baseUrl, apiKey: "" }, "/healthz");
}

export function fetchMetrics(cfg: ApiConfig) {
  return apiFetch<MetricsResponse>(cfg, "/v1/metrics");
}

export function fetchCases(
  cfg: ApiConfig,
  filters: { verdict?: string; tier?: string; status?: string } = {}
) {
  const params = new URLSearchParams();
  if (filters.verdict) params.set("verdict", filters.verdict);
  if (filters.tier) params.set("tier", filters.tier);
  if (filters.status) params.set("status", filters.status);
  const qs = params.toString();
  return apiFetch<{ total: number; items: CaseSummaryItem[] }>(
    cfg,
    `/v1/cases${qs ? `?${qs}` : ""}`
  );
}

export function fetchCaseDetail(cfg: ApiConfig, id: string) {
  return apiFetch<CaseDetailResponse>(cfg, `/v1/cases/${encodeURIComponent(id)}`);
}

export function submitStructuredAudit(cfg: ApiConfig, payload: Record<string, unknown>) {
  return apiFetch<AuditResult>(cfg, "/v1/audit", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function submitPlainEnglishAudit(cfg: ApiConfig, text: string) {
  return apiFetch<AuditResult>(cfg, "/v1/audit", {
    method: "POST",
    headers: { "Content-Type": "text/plain" },
    body: text,
  });
}

export function submitReview(
  cfg: ApiConfig,
  caseRef: string,
  body: { action: "approve" | "reject" | "request_info"; reviewer: string; reason: string }
) {
  return apiFetch<ReviewResult>(cfg, `/v1/cases/${encodeURIComponent(caseRef)}/review`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export async function downloadCasePdf(cfg: ApiConfig, caseRef: string): Promise<Blob> {
  const url = `${cfg.baseUrl.replace(/\/+$/, "")}/v1/cases/${encodeURIComponent(caseRef)}/pdf`;
  const response = await fetch(url, {
    headers: cfg.apiKey.trim() ? { "X-API-Key": cfg.apiKey.trim() } : {},
  });
  if (!response.ok) {
    throw new ApiClientError(response.status, `HTTP_${response.status}`, "Failed to download PDF");
  }
  return await response.blob();
}

export function uploadBatchCsv(cfg: ApiConfig, file: File) {
  const form = new FormData();
  form.append("file", file);
  return apiFetch<BatchSummary>(cfg, "/v1/audit/batch", {
    method: "POST",
    body: form,
  });
}

export function askPolicyQuestion(cfg: ApiConfig, question: string) {
  return apiFetch<PolicyAskResponse>(cfg, "/v1/policy/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });
}

export function verifyAuditChain(cfg: ApiConfig) {
  return apiFetch<ChainVerificationResult>(cfg, "/v1/audit-log/verify");
}

export function fetchLatestEvals(cfg: ApiConfig) {
  return apiFetch<{ rules: EvalSummaryBlock | null; full: EvalSummaryBlock | null }>(
    cfg,
    "/v1/evals/latest"
  );
}
