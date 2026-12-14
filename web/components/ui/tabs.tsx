"use client";

import { cn } from "@/lib/utils";

export interface TabOption {
  id: string;
  label: string;
}

export function Tabs({
  tabs,
  activeTab,
  onChange,
}: {
  tabs: TabOption[];
  activeTab: string;
  onChange: (id: string) => void;
}) {
  return (
    <div
      role="tablist"
      className="inline-flex rounded-md border border-[#222c3f] bg-[#0d131d] p-1"
    >
      {tabs.map((tab) => {
        const active = tab.id === activeTab;
        return (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(tab.id)}
            className={cn(
              "rounded px-3 py-1.5 text-xs font-medium transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 cursor-pointer",
              active
                ? "bg-[#192338] text-slate-100 shadow-sm"
                : "text-slate-400 hover:text-slate-200"
            )}
          >
            {tab.label}
          </button>
        );
      })}
    </div>
  );
}
