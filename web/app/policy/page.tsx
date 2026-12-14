"use client";

import React, { useState } from "react";
import { BookOpen, Send } from "lucide-react";
import { useApiAuth } from "@/lib/auth-context";
import { ApiClientError, askPolicyQuestion } from "@/lib/api-client";
import type { PolicyAskResponse } from "@/lib/types";
import { AuthRequiredNotice, EmptyState, ErrorState } from "@/components/state-banners";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

const QUICK_PROMPTS = [
  "What is the annual outward remittance limit LIM-001?",
  "Which documents are required for P-INVEST transfers?",
  "How does STR-001 structuring detection work?",
  "What triggers BEN-001 high-value new beneficiary review?",
];

export default function PolicyPage() {
  const { apiUrl, apiKey, reportDegraded } = useApiAuth();
  const [question, setQuestion] = useState(QUICK_PROMPTS[0]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [answer, setAnswer] = useState<PolicyAskResponse | null>(null);

  const submitQuestion = async (q: string) => {
    if (!q.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const res = await askPolicyQuestion({ baseUrl: apiUrl, apiKey }, q.trim());
      setAnswer(res);
      reportDegraded(res.degraded, res.degraded_reason);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? `${err.errorCode}: ${err.message}`
          : err instanceof Error
            ? err.message
            : "Policy query failed"
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-lg font-semibold tracking-tight text-slate-100">
          Compliance Policy Q&amp;A
        </h1>
        <p className="text-xs text-slate-400">
          Hybrid BM25 + Gemini vector search with FlashRank reranking and rule-ID validation.
        </p>
      </div>

      {!apiKey.trim() ? <AuthRequiredNotice /> : null}
      {error ? <ErrorState message={error} /> : null}

      <Card>
        <CardContent className="space-y-3 pt-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void submitQuestion(question);
            }}
            className="flex flex-col gap-2 sm:flex-row"
          >
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask a compliance policy question..."
              aria-label="Policy question"
              className="flex-1 rounded-md border border-[#263248] bg-[#090d14] px-3 py-2 text-xs text-slate-100 focus:border-sky-400 focus:outline-none"
            />
            <Button type="submit" disabled={!apiKey || loading}>
              <Send className="h-3.5 w-3.5" />
              <span>{loading ? "Searching..." : "Ask Policy"}</span>
            </Button>
          </form>

          <div className="flex flex-wrap gap-1.5">
            {QUICK_PROMPTS.map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => {
                  setQuestion(q);
                  if (apiKey) void submitQuestion(q);
                }}
                className="rounded border border-[#222c3f] bg-[#0d131d] px-2.5 py-1 text-[11px] text-slate-300 transition-colors hover:border-sky-500/40 hover:text-sky-200 cursor-pointer"
              >
                {q}
              </button>
            ))}
          </div>
        </CardContent>
      </Card>

      {loading ? (
        <Skeleton className="h-44 w-full" />
      ) : !answer ? (
        <EmptyState
          title="Ask a policy question above"
          description="Responses cite exact rendered policy sections from rules_v1.json and fall back to policy excerpts if the daily LLM cap is reached."
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <Card className="lg:col-span-7">
            <CardHeader className="flex flex-row items-center justify-between">
              <CardTitle>Policy Guidance</CardTitle>
              <div className="flex items-center gap-2">
                <Badge className="border-slate-700 bg-slate-800 font-mono text-slate-300">
                  source: {answer.explanation_source}
                </Badge>
                {answer.degraded ? (
                  <Badge className="border-amber-500/35 bg-amber-500/15 text-amber-200">
                    Degraded
                  </Badge>
                ) : null}
              </div>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              <p className="leading-relaxed text-slate-100">{answer.summary}</p>
              <div className="space-y-2">
                {answer.reasons.map((r, idx) => (
                  <div
                    key={`${r.rule_id}-${idx}`}
                    className="rounded border border-[#1d273b] bg-[#0d131d] p-2.5 text-slate-300"
                  >
                    <span className="mr-1.5 font-mono font-semibold text-sky-300">
                      [{r.rule_id}]
                    </span>
                    {r.text}
                  </div>
                ))}
              </div>
              {answer.next_steps.length > 0 ? (
                <div>
                  <p className="mb-1 text-[11px] font-semibold uppercase text-slate-400">
                    Recommended Steps
                  </p>
                  <ul className="list-disc space-y-1 pl-4 text-slate-300">
                    {answer.next_steps.map((step, i) => (
                      <li key={i}>{step}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </CardContent>
          </Card>

          <Card className="lg:col-span-5">
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <BookOpen className="h-4 w-4 text-sky-400" />
                <span>Cited Policy Rules ({answer.citations.length})</span>
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-xs">
              {answer.citations.map((c) => (
                <details
                  key={c.rule_id}
                  className="rounded border border-[#1d273b] bg-[#0d131d] p-2.5"
                >
                  <summary className="cursor-pointer font-medium text-slate-200">
                    <span className="mr-1.5 font-mono text-sky-300">{c.rule_id}</span>
                    {c.title}
                  </summary>
                  <p className="mt-2 text-[11px] text-slate-400">
                    Document: <span className="font-mono text-slate-300">{c.doc}</span>
                    {c.rerank_score !== null && c.rerank_score !== undefined
                      ? ` • rerank=${Number(c.rerank_score).toFixed(3)}`
                      : ""}
                  </p>
                </details>
              ))}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
