"use client";

import React, { useState } from "react";
import { KeyRound, ShieldCheck } from "lucide-react";
import { useApiAuth } from "@/lib/auth-context";
import { Dialog } from "./ui/dialog";
import { Button } from "./ui/button";

export function SettingsDialog() {
  const {
    apiUrl,
    apiKey,
    setApiUrl,
    setApiKey,
    clearApiKey,
    settingsOpen,
    setSettingsOpen,
    refreshHealthAndCap,
  } = useApiAuth();

  const [draftUrl, setDraftUrl] = useState(apiUrl);
  const [draftKey, setDraftKey] = useState(apiKey);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [testing, setTesting] = useState(false);

  const handleSaveAndTest = async (e: React.FormEvent) => {
    e.preventDefault();
    setApiUrl(draftUrl.trim() || "http://127.0.0.1:8000");
    setApiKey(draftKey.trim());
    setTesting(true);
    setStatusMsg(null);
    const res = await refreshHealthAndCap();
    setTesting(false);
    setStatusMsg(res.message);
    if (res.ok && draftKey.trim()) {
      setTimeout(() => setSettingsOpen(false), 350);
    }
  };

  return (
    <Dialog
      open={settingsOpen}
      onClose={() => setSettingsOpen(false)}
      title="API Connection & Credentials"
      description="API keys stay strictly in React memory for this tab session and are never persisted to disk or browser storage."
    >
      <form onSubmit={handleSaveAndTest} className="space-y-3">
        <div>
          <label htmlFor="api-url-input" className="mb-1 block text-xs font-medium text-slate-300">
            Backend API Base URL
          </label>
          <input
            id="api-url-input"
            type="url"
            value={draftUrl}
            onChange={(e) => setDraftUrl(e.target.value)}
            placeholder="http://127.0.0.1:8000"
            className="w-full rounded-md border border-[#2a364d] bg-[#090d14] px-3 py-1.5 font-mono text-xs text-slate-100 focus:border-sky-400 focus:outline-none"
          />
        </div>

        <div>
          <label htmlFor="api-key-input" className="mb-1 block text-xs font-medium text-slate-300">
            X-API-Key (Write or Read-Only)
          </label>
          <div className="relative">
            <KeyRound className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
            <input
              id="api-key-input"
              type="password"
              value={draftKey}
              onChange={(e) => setDraftKey(e.target.value)}
              placeholder="Enter dev-write-key or dev-read-key"
              autoComplete="off"
              className="w-full rounded-md border border-[#2a364d] bg-[#090d14] py-1.5 pl-8 pr-3 font-mono text-xs text-slate-100 focus:border-sky-400 focus:outline-none"
            />
          </div>
        </div>

        {statusMsg ? (
          <div className="flex items-start gap-2 rounded-md border border-[#222c3f] bg-[#0d131d] px-3 py-2 text-xs text-slate-300">
            <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-sky-400" />
            <span>{statusMsg}</span>
          </div>
        ) : null}

        <div className="flex items-center justify-between pt-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              setDraftKey("");
              clearApiKey();
              setStatusMsg("In-memory API key cleared.");
            }}
          >
            Clear Key
          </Button>
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" onClick={() => setSettingsOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" size="sm" disabled={testing}>
              {testing ? "Testing..." : "Save & Connect"}
            </Button>
          </div>
        </div>
      </form>
    </Dialog>
  );
}
