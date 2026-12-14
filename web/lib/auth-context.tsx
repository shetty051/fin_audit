"use client";

import React, { createContext, useCallback, useContext, useMemo, useState } from "react";
import { fetchHealth, fetchMetrics } from "./api-client";

interface AuthContextValue {
  apiUrl: string;
  apiKey: string;
  setApiUrl: (url: string) => void;
  setApiKey: (key: string) => void;
  clearApiKey: () => void;
  settingsOpen: boolean;
  setSettingsOpen: (open: boolean) => void;
  degraded: boolean;
  degradedReason: string | null;
  reportDegraded: (isDegraded: boolean, reason?: string | null) => void;
  refreshHealthAndCap: () => Promise<{ ok: boolean; message: string }>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

const DEFAULT_API_URL =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/+$/, "") || "http://127.0.0.1:8000";

export function ApiAuthProvider({ children }: { children: React.ReactNode }) {
  // Stored strictly in React state (in memory only, never persisted to browser storage).
  const [apiUrl, setApiUrl] = useState<string>(DEFAULT_API_URL);
  const [apiKey, setApiKey] = useState<string>("");
  const [settingsOpen, setSettingsOpen] = useState<boolean>(false);
  const [degraded, setDegraded] = useState<boolean>(false);
  const [degradedReason, setDegradedReason] = useState<string | null>(null);

  const clearApiKey = useCallback(() => setApiKey(""), []);

  const reportDegraded = useCallback((isDegraded: boolean, reason?: string | null) => {
    setDegraded(isDegraded);
    if (isDegraded) {
      setDegradedReason(reason || "LLM daily cap or quota exhausted; rules + template mode active.");
    } else if (reason === null) {
      setDegradedReason(null);
    }
  }, []);

  const refreshHealthAndCap = useCallback(async () => {
    try {
      const health = await fetchHealth(apiUrl);
      if (!apiKey.trim()) {
        return {
          ok: true,
          message: `API reachable (v${health.version}). Enter an X-API-Key to load data.`,
        };
      }
      const metrics = await fetchMetrics({ baseUrl: apiUrl, apiKey });
      setDegraded(metrics.degraded);
      setDegradedReason(
        metrics.degraded
          ? `Global daily LLM cap reached (${metrics.daily_llm_calls_used}/${metrics.daily_llm_call_cap}). Running in rules-and-template mode.`
          : null
      );
      return {
        ok: true,
        message: `Authenticated against v${health.version} (${metrics.total_cases} cases indexed).`,
      };
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Unable to reach API";
      return { ok: false, message: msg };
    }
  }, [apiKey, apiUrl]);

  const value = useMemo<AuthContextValue>(
    () => ({
      apiUrl,
      apiKey,
      setApiUrl,
      setApiKey,
      clearApiKey,
      settingsOpen,
      setSettingsOpen,
      degraded,
      degradedReason,
      reportDegraded,
      refreshHealthAndCap,
    }),
    [
      apiUrl,
      apiKey,
      clearApiKey,
      settingsOpen,
      degraded,
      degradedReason,
      reportDegraded,
      refreshHealthAndCap,
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useApiAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useApiAuth must be used inside ApiAuthProvider");
  }
  return ctx;
}
