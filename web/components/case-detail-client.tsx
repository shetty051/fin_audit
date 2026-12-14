"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, CheckCircle2, Download, FileText, Info, XCircle } from "lucide-react";
import { useApiAuth } from "@/lib/auth-context";
import {
  ApiClientError,
  downloadCasePdf,
  fetchCaseDetail,
  submitReview,
} from "@/lib/api-client";
import type { CaseDetailResponse } from "@/lib/types";
import { formatDateTime, formatInrAmount } from "@/lib/utils";
import { AuthRequiredNotice, EmptyState, ErrorState } from "./state-banners";
import { TraceTimeline } from "./trace-timeline";
import { RuleStatusBadge, StatusBadge, TierBadge, VerdictBadge } from "./ui/badge";
import { Button } from "./ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "./ui/card";
import { Skeleton } from "./ui/skeleton";

const REVIEWABLE_STATUSES = new Set(["pending_review", "info_requested", "OPEN"]);

export function CaseDetailClient({ caseId }: { caseId: string }) {
  const { apiUrl, apiKey } = useApiAuth();
  const [detail, setDetail] = useState<CaseDetailResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const [reviewer, setReviewer] = useState("");
  const [reason, setReason] = useState("");
  const [reviewing, setReviewing] = useState(false);
  const [reviewMsg, setReviewMsg] = useState<string | null>(null);
  const [downloadingPdf, setDownloadingPdf] = useState(false);
  const [refreshTick, setRefreshTick] = useState(0);

  const loadDetail = useCallback(() => {
    setRefreshTick((n) => n + 1);
  }, []);

  useEffect(() => {
    if (!apiKey.trim() || !caseId) return;
    let active = true;
    Promise.resolve()
      .then(() => {
        if (!active) return Promise.reject(new Error("cancelled"));
        setLoading(true);
        setError(null);
        return fetchCaseDetail({ baseUrl: apiUrl, apiKey }, caseId);
      })
      .then((data) => {
        if (active) setDetail(data);
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(
          err instanceof ApiClientError
            ? `${err.errorCode}: ${err.message}`
            : err instanceof Error
              ? err.message
              : "Failed to load case"
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [apiKey, apiUrl, caseId, refreshTick]);

  const handleReview = async (action: "approve" | "reject" | "request_info") => {
    if (!detail) return;
    setReviewing(true);
    setReviewMsg(null);
    setError(null);
    try {
      const res = await submitReview({ baseUrl: apiUrl, apiKey }, String(detail.case_id), {
        action,
        reviewer: reviewer.trim(),
        reason: reason.trim(),
      });
      setReviewMsg(
        `Decision "${res.final_decision}" saved by ${res.reviewer} (hash ${res.audit_log_entry_hash.slice(0, 12)}...).`
      );
      setReason("");
      await loadDetail();
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? `${err.errorCode}: ${err.message}`
          : err instanceof Error
            ? err.message
            : "Review submission failed"
      );
    } finally {
      setReviewing(false);
    }
  };

  const handleDownloadPdf = async () => {
    if (!detail) return;
    setDownloadingPdf(true);
    try {
      const blob = await downloadCasePdf({ baseUrl: apiUrl, apiKey }, String(detail.case_id));
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `case_${detail.request_id}.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to download PDF");
    } finally {
      setDownloadingPdf(false);
    }
  };

  const riskColor =
    (detail?.risk_score ?? 0) >= 70
      ? "bg-rose-500"
      : (detail?.risk_score ?? 0) >= 30
        ? "bg-amber-400"
        : "bg-emerald-400";

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Link href="/console">
            <Button variant="outline" size="sm">
              <ArrowLeft className="h-3.5 w-3.5" />
              <span>Back to Queue</span>
            </Button>
          </Link>
          <div>
            <h1 className="font-mono text-base font-semibold text-slate-100">
              {detail ? detail.request_id : `Case ${caseId}`}
            </h1>
            <p className="text-xs text-slate-400">
              Customer: {detail?.customer_id ?? "-"} • Config: {detail?.config_version ?? "-"}
            </p>
          </div>
        </div>

        {detail ? (
          <Button variant="secondary" size="sm" onClick={handleDownloadPdf} disabled={downloadingPdf}>
            <Download className="h-3.5 w-3.5" />
            <span>{downloadingPdf ? "Exporting..." : "Download 1-Page PDF"}</span>
          </Button>
        ) : null}
      </div>

      {!apiKey.trim() ? <AuthRequiredNotice /> : null}
      {error ? <ErrorState message={error} onRetry={() => void loadDetail()} /> : null}

      {loading && !detail ? (
        <div className="space-y-4">
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-48 w-full" />
        </div>
      ) : !detail ? (
        apiKey.trim() && !error ? (
          <EmptyState title="Case not found" description={`No record found for case ${caseId}.`} />
        ) : null
      ) : (
        <>
          <Card>
            <CardContent className="grid grid-cols-1 gap-4 py-4 md:grid-cols-12">
              <div className="space-y-2 md:col-span-5">
                <p className="text-[11px] uppercase tracking-wider text-slate-400">
                  Verdict &amp; Lifecycle
                </p>
                <div className="flex flex-wrap items-center gap-2">
                  <VerdictBadge verdict={detail.verdict} />
                  <TierBadge tier={detail.tier} />
                  <StatusBadge status={detail.status} />
                </div>
                <p className="font-mono text-xs text-slate-300">
                  {formatInrAmount(detail.decision.amount_inr)}
                  {detail.decision.amount_usd ? ` (USD ${detail.decision.amount_usd})` : ""}
                </p>
              </div>

              <div className="space-y-2 md:col-span-4">
                <div className="flex items-center justify-between text-xs">
                  <span className="text-[11px] uppercase tracking-wider text-slate-400">
                    Composite Risk Score
                  </span>
                  <span className="font-mono font-semibold text-slate-100 tabular-nums">
                    {detail.risk_score} / 100
                  </span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-[#1a2334]">
                  <div
                    className={`h-full rounded-full transition-all duration-300 ${riskColor}`}
                    style={{ width: `${Math.min(100, Math.max(0, detail.risk_score))}%` }}
                  />
                </div>
                <p className="text-[11px] text-slate-400">
                  Source: {detail.explanation_source} • {detail.llm_calls} LLM calls •{" "}
                  {detail.latency_ms.toFixed(1)} ms
                </p>
              </div>

              <div className="space-y-1 text-xs md:col-span-3 md:text-right">
                <p className="text-[11px] uppercase tracking-wider text-slate-400">Timestamps</p>
                <p className="text-slate-300 tabular-nums">
                  Created: {formatDateTime(detail.created_at)}
                </p>
                <p className="text-slate-400 tabular-nums">
                  Reviewed: {formatDateTime(detail.reviewed_at)}
                </p>
              </div>
            </CardContent>
          </Card>

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <Card className="lg:col-span-7">
              <CardHeader>
                <CardTitle>Rule-by-Rule Compliance Evidence</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2.5">
                {detail.decision.results && detail.decision.results.length > 0 ? (
                  detail.decision.results.map((r) => (
                    <div
                      key={r.rule_id}
                      className="flex items-start justify-between gap-3 rounded-md border border-[#1d273b] bg-[#0d131d] p-2.5 text-xs"
                    >
                      <div className="space-y-1">
                        <div className="flex items-center gap-2">
                          <span className="font-mono font-semibold text-slate-100">{r.rule_id}</span>
                          <RuleStatusBadge status={r.status} />
                        </div>
                        <p className="text-slate-300">{r.summary}</p>
                      </div>
                    </div>
                  ))
                ) : (
                  <p className="text-xs text-slate-400">
                    Rule IDs: {detail.rule_ids.join(", ") || "None"}
                  </p>
                )}

                <div className="mt-3 rounded-md border border-[#1d273b] bg-[#0c111b] p-3 text-xs">
                  <p className="font-medium text-slate-100">{detail.explanation.summary}</p>
                  {detail.explanation.next_steps.length > 0 ? (
                    <p className="mt-1.5 text-slate-400">
                      Next steps: {detail.explanation.next_steps.join("; ")}
                    </p>
                  ) : null}
                </div>
              </CardContent>
            </Card>

            <Card className="lg:col-span-5">
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <FileText className="h-4 w-4 text-sky-400" />
                  <span>Human Review Action</span>
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                {detail.final_decision ? (
                  <div className="rounded-md border border-[#1f2c42] bg-[#0d131d] p-3 space-y-1">
                    <p className="font-semibold text-slate-100">
                      Final Decision: <span className="font-mono">{detail.final_decision}</span>
                    </p>
                    <p className="text-slate-300">Reviewer: {detail.reviewer}</p>
                    <p className="text-slate-400">Reason: {detail.review_reason}</p>
                  </div>
                ) : null}

                {reviewMsg ? (
                  <div className="rounded border border-emerald-500/35 bg-emerald-500/10 p-2.5 text-emerald-200">
                    {reviewMsg}
                  </div>
                ) : null}

                {REVIEWABLE_STATUSES.has(detail.status) ? (
                  <div className="space-y-2.5">
                    <div>
                      <label htmlFor="reviewer-name" className="mb-1 block text-slate-300">
                        Reviewer Name
                      </label>
                      <input
                        id="reviewer-name"
                        value={reviewer}
                        onChange={(e) => setReviewer(e.target.value)}
                        placeholder="e.g. priya.analyst"
                        className="w-full rounded border border-[#263248] bg-[#090d14] px-2.5 py-1.5 text-slate-100 focus:border-sky-400 focus:outline-none"
                      />
                    </div>
                    <div>
                      <label htmlFor="review-reason" className="mb-1 block text-slate-300">
                        Written Rationale
                      </label>
                      <textarea
                        id="review-reason"
                        value={reason}
                        onChange={(e) => setReason(e.target.value)}
                        rows={3}
                        placeholder="Document supporting verification checks or rejection grounds..."
                        className="w-full rounded border border-[#263248] bg-[#090d14] px-2.5 py-1.5 text-slate-100 focus:border-sky-400 focus:outline-none"
                      />
                    </div>
                    <div className="flex flex-wrap gap-2 pt-1">
                      <Button
                        variant="success"
                        size="sm"
                        disabled={reviewing || !reviewer.trim() || !reason.trim()}
                        onClick={() => void handleReview("approve")}
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        <span>Approve</span>
                      </Button>
                      <Button
                        variant="danger"
                        size="sm"
                        disabled={reviewing || !reviewer.trim() || !reason.trim()}
                        onClick={() => void handleReview("reject")}
                      >
                        <XCircle className="h-3.5 w-3.5" />
                        <span>Reject</span>
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={reviewing || !reviewer.trim() || !reason.trim()}
                        onClick={() => void handleReview("request_info")}
                      >
                        <Info className="h-3.5 w-3.5" />
                        <span>Request Info</span>
                      </Button>
                    </div>
                  </div>
                ) : (
                  <p className="text-slate-400">
                    Case status is <span className="font-mono text-slate-200">{detail.status}</span>; no pending human review action required.
                  </p>
                )}
              </CardContent>
            </Card>
          </div>

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <Card className="lg:col-span-6">
              <CardHeader>
                <CardTitle>Policy Citations ({detail.citations.length})</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                {detail.citations.length === 0 ? (
                  <p className="text-slate-400">No policy clauses linked.</p>
                ) : (
                  detail.citations.map((c) => (
                    <details
                      key={c.rule_id}
                      className="rounded border border-[#1d273b] bg-[#0d131d] p-2.5"
                    >
                      <summary className="cursor-pointer font-medium text-slate-100">
                        <span className="mr-1.5 font-mono text-sky-300">{c.rule_id}</span>
                        {c.title}
                        <span className="ml-2 font-mono text-[10px] text-slate-400">{c.doc}</span>
                      </summary>
                      <p className="mt-2 leading-relaxed text-slate-300">{c.text}</p>
                    </details>
                  ))
                )}
              </CardContent>
            </Card>

            <Card className="lg:col-span-6">
              <CardHeader>
                <CardTitle>Execution Trace Timeline</CardTitle>
              </CardHeader>
              <CardContent>
                <TraceTimeline steps={detail.trace} />
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
