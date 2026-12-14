"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  AlertTriangle,
  BarChart3,
  BookOpen,
  FilePlus2,
  KeyRound,
  Layers,
  ShieldCheck,
  Upload,
} from "lucide-react";
import { useApiAuth } from "@/lib/auth-context";
import { cn } from "@/lib/utils";
import { Button } from "./ui/button";
import { SettingsDialog } from "./settings-dialog";

const NAV_ITEMS = [
  { href: "/console", label: "Console", icon: Layers },
  { href: "/new", label: "New Audit", icon: FilePlus2 },
  { href: "/batch", label: "Batch CSV", icon: Upload },
  { href: "/policy", label: "Policy Q&A", icon: BookOpen },
  { href: "/integrity", label: "Integrity", icon: ShieldCheck },
  { href: "/evals", label: "Evals", icon: BarChart3 },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { apiKey, setSettingsOpen, degraded, degradedReason } = useApiAuth();

  return (
    <div className="min-h-screen bg-[#090d14] text-slate-100">
      <header className="sticky top-0 z-30 border-b border-[#1c2536] bg-[#0b1019]/95 backdrop-blur-sm">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
          <div className="flex items-center gap-6">
            <Link
              href="/console"
              className="flex items-center gap-2 text-sm font-semibold tracking-tight text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
            >
              <span className="inline-flex h-6 w-6 items-center justify-center rounded bg-sky-500/15 font-mono text-xs font-bold text-sky-300 ring-1 ring-sky-500/35">
                FA
              </span>
              <span>FinAudit</span>
              <span className="hidden rounded border border-[#222c3f] bg-[#101622] px-1.5 py-0.5 font-mono text-[10px] text-slate-400 sm:inline-block">
                ANALYST DESK
              </span>
            </Link>

            <nav aria-label="Primary Navigation" className="flex flex-wrap items-center gap-1">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                const active =
                  pathname === item.href ||
                  (item.href === "/console" && pathname?.startsWith("/case"));
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={cn(
                      "inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400",
                      active
                        ? "bg-[#172133] text-sky-300"
                        : "text-slate-400 hover:bg-[#121a28] hover:text-slate-200"
                    )}
                  >
                    <Icon className="h-3.5 w-3.5" />
                    <span>{item.label}</span>
                  </Link>
                );
              })}
            </nav>
          </div>

          <div className="flex items-center gap-2">
            <Button
              variant={apiKey ? "outline" : "primary"}
              size="sm"
              onClick={() => setSettingsOpen(true)}
            >
              <KeyRound className="h-3.5 w-3.5" />
              <span>{apiKey ? "API Key Active (In-Memory)" : "Configure API Key"}</span>
            </Button>
          </div>
        </div>

        {degraded ? (
          <div
            role="status"
            className="border-t border-amber-500/30 bg-amber-500/10 px-4 py-2 text-xs text-amber-200 sm:px-6"
          >
            <div className="mx-auto flex max-w-7xl items-center gap-2">
              <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-400" />
              <span>
                <strong>Degraded Rules + Template Mode Active:</strong>{" "}
                {degradedReason || "LLM daily cap or quota reached. Deterministic compliance rules remain enforced."}
              </span>
            </div>
          </div>
        ) : null}
      </header>

      <main className="mx-auto max-w-7xl px-4 py-5 sm:px-6">{children}</main>
      <SettingsDialog />
    </div>
  );
}
