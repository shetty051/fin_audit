import React from "react";
import { cn } from "@/lib/utils";
import type { RuleStatus, TriageTier, Verdict } from "@/lib/types";

export function Badge({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium tracking-tight whitespace-nowrap",
        className
      )}
    >
      {children}
    </span>
  );
}

const VERDICT_STYLES: Record<string, string> = {
  APPROVED: "border-emerald-500/35 bg-emerald-500/15 text-emerald-300",
  NEEDS_REVIEW: "border-amber-500/35 bg-amber-500/15 text-amber-300",
  REJECTED: "border-rose-500/35 bg-rose-500/15 text-rose-300",
};

export function VerdictBadge({ verdict }: { verdict: Verdict | string }) {
  return (
    <Badge className={VERDICT_STYLES[verdict] ?? "border-slate-600 bg-slate-800 text-slate-300"}>
      {verdict}
    </Badge>
  );
}

export function TierBadge({ tier }: { tier: TriageTier | string }) {
  const cls =
    tier === "TIER_0"
      ? "border-sky-500/35 bg-sky-500/12 text-sky-300"
      : "border-violet-500/35 bg-violet-500/15 text-violet-300";
  return <Badge className={cls}>{tier}</Badge>;
}

export function StatusBadge({ status }: { status: string }) {
  const styles: Record<string, string> = {
    pending_review: "border-amber-500/30 bg-amber-500/10 text-amber-200",
    approved: "border-emerald-500/30 bg-emerald-500/10 text-emerald-200",
    APPROVED: "border-emerald-500/30 bg-emerald-500/10 text-emerald-200",
    rejected: "border-rose-500/30 bg-rose-500/10 text-rose-200",
    REJECTED: "border-rose-500/30 bg-rose-500/10 text-rose-200",
    info_requested: "border-sky-500/30 bg-sky-500/10 text-sky-200",
  };
  return (
    <Badge className={styles[status] ?? "border-slate-700 bg-slate-800/80 text-slate-300"}>
      {status}
    </Badge>
  );
}

export function RuleStatusBadge({ status }: { status: RuleStatus }) {
  const styles: Record<RuleStatus, string> = {
    pass: "border-emerald-500/30 bg-emerald-500/12 text-emerald-300",
    warn: "border-amber-500/35 bg-amber-500/15 text-amber-300",
    fail: "border-rose-500/35 bg-rose-500/15 text-rose-300",
  };
  return <Badge className={cn("uppercase font-mono text-[10px]", styles[status])}>{status}</Badge>;
}
