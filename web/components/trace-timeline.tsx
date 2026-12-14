"use client";

import { Clock, Cpu } from "lucide-react";
import type { TraceStep } from "@/lib/types";
import { Badge } from "./ui/badge";

export function TraceTimeline({
  steps,
  animated = false,
}: {
  steps: TraceStep[];
  animated?: boolean;
}) {
  if (!steps || steps.length === 0) {
    return <p className="text-xs text-slate-400">No execution trace steps recorded.</p>;
  }

  return (
    <ol className="space-y-2.5">
      {steps.map((step, idx) => (
        <li
          key={`${step.name}-${idx}`}
          style={animated ? { animationDelay: `${idx * 90}ms` } : undefined}
          className={`relative rounded-md border border-[#1e283b] bg-[#0d131d] p-3 ${
            animated ? "animate-trace-step" : ""
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-sky-500/15 font-mono text-[10px] font-semibold text-sky-300">
                {idx + 1}
              </span>
              <span className="inline-flex items-center gap-1.5 font-mono text-xs font-semibold text-slate-100">
                <Cpu className="h-3.5 w-3.5 text-sky-400" />
                {step.name}
              </span>
            </div>
            <Badge className="border-[#2a364d] bg-[#161f30] font-mono text-[11px] text-slate-300 tabular-nums">
              <Clock className="mr-1 h-3 w-3 text-slate-400" />
              {step.duration_ms.toFixed(2)} ms
            </Badge>
          </div>
          {step.key_state_change && Object.keys(step.key_state_change).length > 0 ? (
            <pre className="mt-2 overflow-x-auto rounded bg-[#090d14] p-2 font-mono text-[11px] text-slate-300">
              {JSON.stringify(step.key_state_change, null, 2)}
            </pre>
          ) : null}
        </li>
      ))}
    </ol>
  );
}
