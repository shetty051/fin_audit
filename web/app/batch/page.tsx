"use client";

import React, { useState } from "react";
import Link from "next/link";
import { FileSpreadsheet, UploadCloud } from "lucide-react";
import { useApiAuth } from "@/lib/auth-context";
import { ApiClientError, uploadBatchCsv } from "@/lib/api-client";
import type { BatchSummary } from "@/lib/types";
import { AuthRequiredNotice, EmptyState, ErrorState } from "@/components/state-banners";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

export default function BatchPage() {
  const { apiUrl, apiKey, reportDegraded } = useApiAuth();
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [summary, setSummary] = useState<BatchSummary | null>(null);

  const runUpload = async (file: File) => {
    if (!apiKey.trim()) {
      setError("Please configure a write X-API-Key in Settings first.");
      return;
    }
    setUploading(true);
    setError(null);
    try {
      const res = await uploadBatchCsv({ baseUrl: apiUrl, apiKey }, file);
      setSummary(res);
      reportDegraded(res.degraded, res.degraded_reason);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? `${err.errorCode}: ${err.message}`
          : err instanceof Error
            ? err.message
            : "Batch CSV processing failed"
      );
    } finally {
      setUploading(false);
    }
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragActive(false);
    const file = e.dataTransfer.files?.[0];
    if (file) {
      setSelectedFile(file);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold tracking-tight text-slate-100">
            Batch CSV Remittance Audit
          </h1>
          <p className="text-xs text-slate-400">
            Process up to 1,000 CSV transfers concurrently with Tier 0 fast-path savings.
          </p>
        </div>
        <Link href="/console">
          <Button variant="outline" size="sm">
            View Persisted Cases
          </Button>
        </Link>
      </div>

      {!apiKey.trim() ? <AuthRequiredNotice /> : null}
      {error ? <ErrorState message={error} /> : null}

      <Card>
        <CardContent className="pt-5">
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragActive(true);
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={handleDrop}
            className={`flex flex-col items-center justify-center rounded-lg border-2 border-dashed px-6 py-8 text-center transition-colors ${
              dragActive
                ? "border-sky-400 bg-sky-500/10"
                : "border-[#2a364d] bg-[#0c111b] hover:border-[#3b4c6b]"
            }`}
          >
            <UploadCloud className="mb-2 h-8 w-8 text-sky-400" />
            <p className="text-sm font-medium text-slate-100">
              Drop a remittance CSV file here, or choose from disk
            </p>
            <p className="mt-1 text-xs text-slate-400">
              Sample file available at{" "}
              <code className="font-mono text-slate-300">backend/data/samples/batch_sample.csv</code>
            </p>
            <div className="mt-4 flex flex-wrap items-center justify-center gap-3">
              <label className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-md border border-[#2a364d] bg-[#161f30] px-3 text-xs font-medium text-slate-200 hover:bg-[#1d283d]">
                <FileSpreadsheet className="h-3.5 w-3.5 text-sky-400" />
                <span>{selectedFile ? selectedFile.name : "Select CSV File"}</span>
                <input
                  type="file"
                  accept=".csv,text/csv"
                  className="sr-only"
                  onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
                />
              </label>
              <Button
                size="sm"
                disabled={!selectedFile || !apiKey || uploading}
                onClick={() => selectedFile && void runUpload(selectedFile)}
              >
                {uploading ? "Auditing Batch..." : "Run Batch Audit"}
              </Button>
            </div>
          </div>

          {uploading ? (
            <div className="mt-4 space-y-2">
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#1a2334]">
                <div className="h-full w-2/3 animate-pulse rounded-full bg-sky-400" />
              </div>
              <p className="text-xs text-slate-400">
                Running Tier 0 rules, Tier 1 agent, and appending SHA-256 audit log entries...
              </p>
            </div>
          ) : null}
        </CardContent>
      </Card>

      {uploading && !summary ? (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-20 w-full" />
        </div>
      ) : !summary ? (
        <EmptyState
          title="No batch executed yet"
          description="Select or drop a CSV file above to inspect verdict counts, Tier 0 savings, and execution duration."
        />
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Card>
              <CardContent className="py-3.5">
                <p className="text-[11px] uppercase text-slate-400">Processed</p>
                <p className="mt-1 text-xl font-semibold text-slate-100 tabular-nums">
                  {summary.processed} / {summary.total_rows}
                </p>
                <p className="text-[11px] text-slate-400">Errors: {summary.errors}</p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="py-3.5">
                <p className="text-[11px] uppercase text-slate-400">Tier Split</p>
                <p className="mt-1 font-mono text-sm font-semibold text-sky-300 tabular-nums">
                  T0 {summary.counts_by_tier["TIER_0"] ?? 0} / T1{" "}
                  {summary.counts_by_tier["TIER_1"] ?? 0}
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="py-3.5">
                <p className="text-[11px] uppercase text-slate-400">LLM Calls Saved</p>
                <p className="mt-1 text-xl font-semibold text-emerald-300 tabular-nums">
                  {summary.llm_calls_saved}
                </p>
                <p className="text-[11px] text-slate-400 tabular-nums">
                  Used {summary.llm_calls_used} vs {summary.llm_calls_always_agent_baseline} baseline
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="py-3.5">
                <p className="text-[11px] uppercase text-slate-400">Duration</p>
                <p className="mt-1 text-xl font-semibold text-slate-100 tabular-nums">
                  {(summary.total_ms / 1000).toFixed(2)} s
                </p>
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Verdict Breakdown</CardTitle>
            </CardHeader>
            <CardContent>
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-[#1c2536] text-[11px] uppercase text-slate-400">
                    <th className="py-2 font-medium">Verdict</th>
                    <th className="py-2 font-medium text-right">Rows</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#172030]">
                  {Object.entries(summary.counts_by_verdict).map(([verdict, count]) => (
                    <tr key={verdict}>
                      <td className="py-2 font-mono text-slate-200">{verdict}</td>
                      <td className="py-2 text-right font-mono tabular-nums text-slate-100">
                        {count}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
