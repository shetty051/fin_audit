"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { RefreshCw, Search } from "lucide-react";
import { useApiAuth } from "@/lib/auth-context";
import { ApiClientError, fetchCases, fetchMetrics } from "@/lib/api-client";
import type { CaseSummaryItem, MetricsResponse } from "@/lib/types";
import { formatDateTime } from "@/lib/utils";
import { AuthRequiredNotice, EmptyState, ErrorState } from "@/components/state-banners";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton, TableSkeleton } from "@/components/ui/skeleton";
import { StatusBadge, TierBadge, VerdictBadge } from "@/components/ui/badge";

export default function ConsolePage() {
  const { apiUrl, apiKey, reportDegraded } = useApiAuth();
  const [cases, setCases] = useState<CaseSummaryItem[]>([]);
  const [metrics, setMetrics] = useState<MetricsResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const [verdictFilter, setVerdictFilter] = useState("");
  const [tierFilter, setTierFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [refreshTick, setRefreshTick] = useState(0);

  const loadData = useCallback(() => {
    setRefreshTick((n) => n + 1);
  }, []);

  useEffect(() => {
    if (!apiKey.trim()) return;
    let active = true;
    const cfg = { baseUrl: apiUrl, apiKey };
    Promise.resolve()
      .then(() => {
        if (!active) return Promise.reject(new Error("cancelled"));
        setLoading(true);
        setError(null);
        return Promise.all([
          fetchCases(cfg, { verdict: verdictFilter, tier: tierFilter, status: statusFilter }),
          fetchMetrics(cfg),
        ]);
      })
      .then(([caseRes, metricsRes]) => {
        if (!active) return;
        setCases(caseRes.items);
        setMetrics(metricsRes);
        reportDegraded(
          metricsRes.degraded,
          metricsRes.degraded
            ? `Daily LLM cap reached (${metricsRes.daily_llm_calls_used}/${metricsRes.daily_llm_call_cap}).`
            : null
        );
      })
      .catch((err: unknown) => {
        if (!active) return;
        const msg =
          err instanceof ApiClientError
            ? `${err.errorCode}: ${err.message}`
            : err instanceof Error
              ? err.message
              : "Failed to load compliance console";
        setError(msg);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [apiKey, apiUrl, verdictFilter, tierFilter, statusFilter, refreshTick, reportDegraded]);

  const filteredCases = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return cases;
    return cases.filter(
      (item) =>
        item.request_id.toLowerCase().includes(q) ||
        item.customer_id.toLowerCase().includes(q) ||
        item.rule_ids.some((r) => r.toLowerCase().includes(q)) ||
        String(item.case_id) === q
    );
  }, [cases, searchQuery]);

  const tier0Count = metrics?.counts_by_tier["TIER_0"] ?? 0;
  const totalCount = metrics?.total_cases ?? 0;
  const tier0Pct = totalCount > 0 ? ((tier0Count / totalCount) * 100).toFixed(1) : "0.0";

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold tracking-tight text-slate-100">
            Compliance Case Console
          </h1>
          <p className="text-xs text-slate-400">
            Live triage queue, verdict distribution, and Tier 0 deterministic savings.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => void loadData()} disabled={!apiKey || loading}>
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            <span>Refresh</span>
          </Button>
          <Link href="/new">
            <Button size="sm">New Audit</Button>
          </Link>
        </div>
      </div>

      {!apiKey.trim() ? <AuthRequiredNotice /> : null}
      {error ? <ErrorState message={error} onRetry={() => void loadData()} /> : null}

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardContent className="py-3.5">
            <p className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
              Total Cases
            </p>
            {loading && !metrics ? (
              <Skeleton className="mt-2 h-7 w-16" />
            ) : (
              <p className="mt-1 text-2xl font-semibold text-slate-100 tabular-nums">
                {metrics?.total_cases ?? 0}
              </p>
            )}
            <p className="mt-1 text-[11px] text-slate-400">
              Pending review: {metrics?.counts_by_status["pending_review"] ?? 0}
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="py-3.5">
            <p className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
              Verdict Mix
            </p>
            {loading && !metrics ? (
              <Skeleton className="mt-2 h-7 w-40" />
            ) : (
              <div className="mt-1.5 flex flex-wrap items-center gap-2 font-mono text-xs tabular-nums">
                <span className="text-emerald-300">
                  APP {metrics?.counts_by_verdict["APPROVED"] ?? 0}
                </span>
                <span className="text-slate-600">/</span>
                <span className="text-amber-300">
                  REV {metrics?.counts_by_verdict["NEEDS_REVIEW"] ?? 0}
                </span>
                <span className="text-slate-600">/</span>
                <span className="text-rose-300">
                  REJ {metrics?.counts_by_verdict["REJECTED"] ?? 0}
                </span>
              </div>
            )}
            <p className="mt-2 text-[11px] text-slate-400">Live SQLite distribution</p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="py-3.5">
            <p className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
              Handled at Tier 0
            </p>
            {loading && !metrics ? (
              <Skeleton className="mt-2 h-7 w-20" />
            ) : (
              <p className="mt-1 text-2xl font-semibold text-sky-300 tabular-nums">{tier0Pct}%</p>
            )}
            <p className="mt-1 text-[11px] text-slate-400 tabular-nums">
              {tier0Count} of {totalCount} zero-LLM cases
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="py-3.5">
            <p className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
              LLM Calls Saved
            </p>
            {loading && !metrics ? (
              <Skeleton className="mt-2 h-7 w-16" />
            ) : (
              <p className="mt-1 text-2xl font-semibold text-emerald-300 tabular-nums">
                {metrics?.llm_calls_saved ?? 0}
              </p>
            )}
            <p className="mt-1 text-[11px] text-slate-400 tabular-nums">
              Daily cap: {metrics?.daily_llm_calls_used ?? 0} /{" "}
              {metrics?.daily_llm_call_cap ?? "-"}
            </p>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <CardTitle>Audit Queue ({filteredCases.length})</CardTitle>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
              <input
                type="search"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search ID, customer, rule..."
                aria-label="Search cases"
                className="h-7 rounded-md border border-[#263248] bg-[#090d14] pl-8 pr-2.5 text-xs text-slate-100 focus:border-sky-400 focus:outline-none"
              />
            </div>

            <select
              aria-label="Filter by verdict"
              value={verdictFilter}
              onChange={(e) => setVerdictFilter(e.target.value)}
              className="h-7 rounded-md border border-[#263248] bg-[#090d14] px-2 text-xs text-slate-200 focus:border-sky-400 focus:outline-none"
            >
              <option value="">All Verdicts</option>
              <option value="APPROVED">APPROVED</option>
              <option value="NEEDS_REVIEW">NEEDS_REVIEW</option>
              <option value="REJECTED">REJECTED</option>
            </select>

            <select
              aria-label="Filter by tier"
              value={tierFilter}
              onChange={(e) => setTierFilter(e.target.value)}
              className="h-7 rounded-md border border-[#263248] bg-[#090d14] px-2 text-xs text-slate-200 focus:border-sky-400 focus:outline-none"
            >
              <option value="">All Tiers</option>
              <option value="TIER_0">TIER_0</option>
              <option value="TIER_1">TIER_1</option>
            </select>

            <select
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="h-7 rounded-md border border-[#263248] bg-[#090d14] px-2 text-xs text-slate-200 focus:border-sky-400 focus:outline-none"
            >
              <option value="">All Statuses</option>
              <option value="pending_review">pending_review</option>
              <option value="approved">approved</option>
              <option value="rejected">rejected</option>
              <option value="info_requested">info_requested</option>
              <option value="APPROVED">APPROVED</option>
              <option value="REJECTED">REJECTED</option>
            </select>
          </div>
        </CardHeader>

        <CardContent>
          {loading ? (
            <TableSkeleton rows={6} />
          ) : filteredCases.length === 0 ? (
            <EmptyState
              title="No matching compliance cases"
              description={
                apiKey
                  ? "Submit a new transfer on /new or upload a batch CSV on /batch to populate the queue."
                  : "Enter your API key in Settings to load persisted cases."
              }
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-[#1c2536] text-[11px] uppercase tracking-wider text-slate-400">
                    <th className="py-2 pr-3 font-medium">Request</th>
                    <th className="py-2 pr-3 font-medium">Customer</th>
                    <th className="py-2 pr-3 font-medium">Verdict</th>
                    <th className="py-2 pr-3 font-medium">Risk</th>
                    <th className="py-2 pr-3 font-medium">Tier</th>
                    <th className="py-2 pr-3 font-medium">Status</th>
                    <th className="py-2 pr-3 font-medium">Rules</th>
                    <th className="py-2 font-medium text-right">Updated</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#172030]">
                  {filteredCases.map((item) => (
                    <tr
                      key={item.case_id}
                      className="transition-colors hover:bg-[#141c2b]"
                    >
                      <td className="py-2.5 pr-3 font-mono font-medium">
                        <Link
                          href={`/case?id=${item.case_id}`}
                          className="text-sky-300 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                        >
                          {item.request_id}
                        </Link>
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-slate-300">{item.customer_id}</td>
                      <td className="py-2.5 pr-3">
                        <VerdictBadge verdict={item.verdict} />
                      </td>
                      <td className="py-2.5 pr-3 font-mono tabular-nums text-slate-200">
                        {item.risk_score}
                      </td>
                      <td className="py-2.5 pr-3">
                        <TierBadge tier={item.tier} />
                      </td>
                      <td className="py-2.5 pr-3">
                        <StatusBadge status={item.status} />
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-[11px] text-slate-400">
                        {item.rule_ids.slice(0, 3).join(", ")}
                        {item.rule_ids.length > 3 ? ` +${item.rule_ids.length - 3}` : ""}
                      </td>
                      <td className="py-2.5 text-right text-[11px] text-slate-400 tabular-nums">
                        {formatDateTime(item.updated_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
