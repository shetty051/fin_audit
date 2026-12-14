"use client";

import { AlertCircle, Inbox, KeyRound } from "lucide-react";
import { useApiAuth } from "@/lib/auth-context";
import { Button } from "./ui/button";
import { Card, CardContent } from "./ui/card";

export function AuthRequiredNotice() {
  const { setSettingsOpen } = useApiAuth();
  return (
    <Card className="border-sky-500/30 bg-[#0e1523]">
      <CardContent className="flex flex-wrap items-center justify-between gap-4 py-4">
        <div className="flex items-start gap-3">
          <KeyRound className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
          <div>
            <p className="text-sm font-medium text-slate-100">API key required in memory</p>
            <p className="text-xs text-slate-400">
              Open Settings to provide your read or write `X-API-Key` for live API queries.
            </p>
          </div>
        </div>
        <Button size="sm" onClick={() => setSettingsOpen(true)}>
          Open Settings
        </Button>
      </CardContent>
    </Card>
  );
}

export function ErrorState({
  title = "Request failed",
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <Card className="border-rose-500/30 bg-rose-950/15" role="alert">
      <CardContent className="flex flex-wrap items-center justify-between gap-3 py-4">
        <div className="flex items-start gap-2.5">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
          <div>
            <p className="text-xs font-semibold text-rose-200">{title}</p>
            <p className="text-xs text-rose-300/90">{message}</p>
          </div>
        </div>
        {onRetry ? (
          <Button variant="outline" size="sm" onClick={onRetry}>
            Retry
          </Button>
        ) : null}
      </CardContent>
    </Card>
  );
}

export function EmptyState({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-[#263248] bg-[#0c111b] px-4 py-10 text-center">
      <Inbox className="mb-2 h-6 w-6 text-slate-500" />
      <p className="text-sm font-medium text-slate-200">{title}</p>
      <p className="mt-1 max-w-md text-xs text-slate-400">{description}</p>
    </div>
  );
}
