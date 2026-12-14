"use client";

import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { useApiAuth } from "@/lib/auth-context";
import { ApiClientError, fetchLatestEvals } from "@/lib/api-client";
import type { EvalSummaryBlock } from "@/lib/types";
import { AuthRequiredNotice, EmptyState, ErrorState } from "@/components/state-banners";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs } from "@/components/ui/tabs";

export default function EvalsPage() {
  const { apiUrl, apiKey } = useApiAuth();
  const [rulesEval, setRulesEval] = useState<EvalSummaryBlock | null>(null);
  const [fullEval, setFullEval] = useState<EvalSummaryBlock | null>(null);
  const [tab, setTab] = useState("rules");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);

  const loadEvals = useCallback(() => {
    setRefreshTick((n) => n + 1);
  }, []);

  useEffect(() => {
    if (!apiKey.trim()) return;
    let active = true;
    Promise.resolve()
      .then(() => {
        if (!active) return Promise.reject(new Error("cancelled"));
        setLoading(true);
        setError(null);
        return fetchLatestEvals({ baseUrl: apiUrl, apiKey });
      })
      .then((res) => {
        if (!active) return;
        setRulesEval(res.rules);
        setFullEval(res.full);
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(
          err instanceof ApiClientError
            ? `${err.errorCode}: ${err.message}`
            : err instanceof Error
              ? err.message
              : "Failed to load evals"
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [apiKey, apiUrl, refreshTick]);

  const active = tab === "rules" ? rulesEval : fullEval;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold tracking-tight text-slate-100">
            Evaluation Scoreboard
          </h1>
          <p className="text-xs text-slate-400">
            Latest golden, red-team, sanctions FN=0 gate, and Tier 0 LLM reduction metrics.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Tabs
            tabs={[
              { id: "rules", label: "Rules Gate (--mode rules)" },
              { id: "full", label: "Full Agent (--mode full)" },
            ]}
            activeTab={tab}
            onChange={setTab}
          />
          <Button variant="outline" size="sm" onClick={() => void loadEvals()} disabled={!apiKey || loading}>
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            <span>Refresh</span>
          </Button>
        </div>
      </div>

      {!apiKey.trim() ? <AuthRequiredNotice /> : null}
      {error ? <ErrorState message={error} onRetry={() => void loadEvals()} /> : null}

      {loading && !active ? (
        <Skeleton className="h-56 w-full" />
      ) : !active ? (
        <EmptyState
          title={`No ${tab} evaluation artifact found`}
          description="Run `python -m evals.run --mode rules` from the repository root to populate evaluation scoreboards."
        />
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            <Card>
              <CardContent className="py-3">
                <p className="text-[11px] uppercase text-slate-400">Verdict Accuracy</p>
                <p className="mt-1 font-mono text-xl font-semibold text-emerald-300 tabular-nums">
                  {active.verdict_accuracy_overall.toFixed(2)}%
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="py-3">
                <p className="text-[11px] uppercase text-slate-400">Sanctions FN</p>
                <p className="mt-1 font-mono text-xl font-semibold text-slate-100 tabular-nums">
                  {active.sanctions_false_negatives}
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="py-3">
                <p className="text-[11px] uppercase text-slate-400">Clean-Name FP</p>
                <p className="mt-1 font-mono text-xl font-semibold text-slate-100 tabular-nums">
                  {active.false_positive_rate_clean_names.toFixed(2)}%
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="py-3">
                <p className="text-[11px] uppercase text-slate-400">Citation Acc</p>
                <p className="mt-1 font-mono text-xl font-semibold text-sky-300 tabular-nums">
                  {active.citation_accuracy.toFixed(2)}%
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="py-3">
                <p className="text-[11px] uppercase text-slate-400">Tier 0 Savings</p>
                <p className="mt-1 font-mono text-xl font-semibold text-sky-300 tabular-nums">
                  {(active.llm_call_reduction_pct ?? 0).toFixed(1)}%
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="py-3">
                <p className="text-[11px] uppercase text-slate-400">P95 Latency</p>
                <p className="mt-1 font-mono text-xl font-semibold text-slate-100 tabular-nums">
                  {active.p95_latency_ms.toFixed(2)} ms
                </p>
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <CardTitle>Accuracy by Category ({active.total_cases} Cases)</CardTitle>
              <Badge className="border-slate-700 bg-slate-800 font-mono text-slate-300">
                golden={active.golden_count} • redteam={active.redteam_count}
              </Badge>
            </CardHeader>
            <CardContent>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-[#1c2536] text-[11px] uppercase text-slate-400">
                      <th className="py-2 font-medium">Category</th>
                      <th className="py-2 font-medium text-right">Passed</th>
                      <th className="py-2 font-medium text-right">Total</th>
                      <th className="py-2 font-medium text-right">Accuracy</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#172030]">
                    {Object.entries(active.verdict_accuracy_by_category)
                      .sort(([a], [b]) => a.localeCompare(b))
                      .map(([cat, stats]) => (
                        <tr key={cat}>
                          <td className="py-2 font-mono text-slate-200">{cat}</td>
                          <td className="py-2 text-right font-mono tabular-nums text-slate-300">
                            {stats.passed}
                          </td>
                          <td className="py-2 text-right font-mono tabular-nums text-slate-400">
                            {stats.total}
                          </td>
                          <td className="py-2 text-right font-mono tabular-nums text-emerald-300">
                            {stats.accuracy.toFixed(2)}%
                          </td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
