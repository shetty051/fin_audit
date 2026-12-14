"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import { useApiAuth } from "@/lib/auth-context";
import { ApiClientError, verifyAuditChain } from "@/lib/api-client";
import type { ChainVerificationResult } from "@/lib/types";
import { AuthRequiredNotice, ErrorState } from "@/components/state-banners";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

export default function IntegrityPage() {
  const { apiUrl, apiKey } = useApiAuth();
  const [chain, setChain] = useState<ChainVerificationResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);

  const runVerify = useCallback(() => {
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
        return verifyAuditChain({ baseUrl: apiUrl, apiKey });
      })
      .then((res) => {
        if (active) setChain(res);
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(
          err instanceof ApiClientError
            ? `${err.errorCode}: ${err.message}`
            : err instanceof Error
              ? err.message
              : "Verification failed"
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [apiKey, apiUrl, refreshTick]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold tracking-tight text-slate-100">
            Audit Log Chain Integrity
          </h1>
          <p className="text-xs text-slate-400">
            Recompute every SHA-256 hash link across the append-only SQLite `audit_log`.
          </p>
        </div>
        <Button size="sm" onClick={() => void runVerify()} disabled={!apiKey || loading}>
          {loading ? "Verifying..." : "Verify Hash Chain"}
        </Button>
      </div>

      {!apiKey.trim() ? <AuthRequiredNotice /> : null}
      {error ? <ErrorState message={error} onRetry={() => void runVerify()} /> : null}

      {loading && !chain ? (
        <Skeleton className="h-44 w-full" />
      ) : chain ? (
        <Card
          className={
            chain.valid
              ? "border-emerald-500/30 bg-[#0e191a]"
              : "border-rose-500/40 bg-rose-950/20"
          }
        >
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle className="flex items-center gap-2">
              {chain.valid ? (
                <ShieldCheck className="h-5 w-5 text-emerald-400" />
              ) : (
                <ShieldAlert className="h-5 w-5 text-rose-400" />
              )}
              <span>
                {chain.valid ? "Cryptographic Chain Intact" : "Tampering Detected in Audit Log"}
              </span>
            </CardTitle>
            <Badge
              className={
                chain.valid
                  ? "border-emerald-500/35 bg-emerald-500/15 text-emerald-300"
                  : "border-rose-500/35 bg-rose-500/15 text-rose-300"
              }
            >
              {chain.valid ? "VALID" : "BROKEN"}
            </Badge>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="rounded border border-[#1f293d] bg-[#090d14] p-3">
                <p className="text-[11px] uppercase text-slate-400">Verified Entries</p>
                <p className="mt-1 font-mono text-lg font-semibold text-slate-100 tabular-nums">
                  {chain.checked_entries}
                </p>
              </div>
              <div className="rounded border border-[#1f293d] bg-[#090d14] p-3 sm:col-span-2">
                <p className="text-[11px] uppercase text-slate-400">Chain Head Hash (SHA-256)</p>
                <p className="mt-1 break-all font-mono text-xs text-sky-300">{chain.head_hash}</p>
              </div>
            </div>

            {!chain.valid ? (
              <div className="rounded border border-rose-500/35 bg-rose-950/30 p-3 text-rose-200">
                <p className="font-semibold">
                  First Broken Entry ID:{" "}
                  <span className="font-mono">{chain.first_broken_id}</span>
                </p>
                <p className="mt-1 font-mono text-xs text-rose-300">{chain.reason}</p>
              </div>
            ) : null}
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
