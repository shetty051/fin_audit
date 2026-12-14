"use client";

import React, { useState } from "react";
import Link from "next/link";
import { ArrowRight, Play, Sparkles } from "lucide-react";
import { useApiAuth } from "@/lib/auth-context";
import {
  ApiClientError,
  submitPlainEnglishAudit,
  submitStructuredAudit,
} from "@/lib/api-client";
import type { AuditResult } from "@/lib/types";
import { formatInrAmount } from "@/lib/utils";
import { AuthRequiredNotice, EmptyState, ErrorState } from "@/components/state-banners";
import { TraceTimeline } from "@/components/trace-timeline";
import { Badge, TierBadge, VerdictBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs } from "@/components/ui/tabs";

const CURRENCIES = ["INR", "USD", "EUR", "GBP", "CAD", "AUD", "AED", "SGD"];
const PURPOSES = [
  "P-EDU",
  "P-TRAVEL",
  "P-GIFT",
  "P-MED",
  "P-FAMILY",
  "P-INVEST",
  "P-PROPERTY",
  "P-CRYPTO",
  "P-PROHIBITED-EXAMPLE",
];

export default function NewAuditPage() {
  const { apiUrl, apiKey, reportDegraded } = useApiAuth();
  const [tab, setTab] = useState("structured");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AuditResult | null>(null);

  const [requestId, setRequestId] = useState(() => `AUD-${Date.now().toString().slice(-6)}`);
  const [direction, setDirection] = useState<"outward" | "inward">("outward");
  const [customerId, setCustomerId] = useState("SYN-CUST-001");
  const [kycTier, setKycTier] = useState("3");
  const [residency, setResidency] = useState("IN");
  const [benName, setBenName] = useState("Boston Technical University");
  const [benCountry, setBenCountry] = useState("US");
  const [benIsNew, setBenIsNew] = useState(false);
  const [amount, setAmount] = useState("250000.00");
  const [currency, setCurrency] = useState("INR");
  const [purposeCode, setPurposeCode] = useState("P-EDU");
  const [documents, setDocuments] = useState("admission_letter, fee_invoice");
  const [notes, setNotes] = useState("");
  const [plainText, setPlainText] = useState(
    "Customer SYN-CUST-001 (KYC tier 3, resident IN) wants to send 250000 INR to Boston Technical University in US for P-EDU tuition with admission_letter and fee_invoice."
  );

  const handleStructuredSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const res = await submitStructuredAudit(
        { baseUrl: apiUrl, apiKey },
        {
          request_id: requestId.trim(),
          direction,
          customer: {
            id: customerId.trim(),
            kyc_tier: Number(kycTier),
            residency: residency.trim().toUpperCase(),
          },
          beneficiary: {
            name: benName.trim(),
            country: benCountry.trim().toUpperCase(),
            is_new: benIsNew,
          },
          amount: amount.trim(),
          currency,
          purpose_code: purposeCode,
          documents: documents
            .split(",")
            .map((d) => d.trim())
            .filter(Boolean),
          notes,
        }
      );
      setResult(res);
      reportDegraded(res.degraded, res.degraded_reason);
      setRequestId(`AUD-${Date.now().toString().slice(-6)}`);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? `${err.errorCode}: ${err.message}`
          : err instanceof Error
            ? err.message
            : "Audit failed"
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handlePlainSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const res = await submitPlainEnglishAudit({ baseUrl: apiUrl, apiKey }, plainText.trim());
      setResult(res);
      reportDegraded(res.degraded, res.degraded_reason);
    } catch (err) {
      if (err instanceof ApiClientError && Array.isArray(err.details) && err.details[0]) {
        const extra = err.details[0] as { missing_fields?: string[] };
        const missing = extra.missing_fields?.length
          ? ` Missing: ${extra.missing_fields.join(", ")}`
          : "";
        setError(`${err.errorCode}: ${err.message}${missing}`);
      } else {
        setError(err instanceof Error ? err.message : "Plain-English audit failed");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold tracking-tight text-slate-100">
            New Remittance Audit
          </h1>
          <p className="text-xs text-slate-400">
            Submit structured JSON or plain-English descriptions through Tier 0/1 triage.
          </p>
        </div>
        <Tabs
          tabs={[
            { id: "structured", label: "Structured Form" },
            { id: "plain", label: "Describe in Plain English" },
          ]}
          activeTab={tab}
          onChange={setTab}
        />
      </div>

      {!apiKey.trim() ? <AuthRequiredNotice /> : null}
      {error ? <ErrorState message={error} /> : null}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <Card className="lg:col-span-6">
          <CardHeader>
            <CardTitle>
              {tab === "structured" ? "Structured Remittance Request" : "Plain-English Intake"}
            </CardTitle>
          </CardHeader>
          <CardContent>
            {tab === "structured" ? (
              <form onSubmit={handleStructuredSubmit} className="space-y-3 text-xs">
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="mb-1 block text-slate-300">Request ID</label>
                    <input
                      value={requestId}
                      onChange={(e) => setRequestId(e.target.value)}
                      required
                      className="w-full rounded border border-[#263248] bg-[#090d14] px-2.5 py-1.5 font-mono text-slate-100 focus:border-sky-400 focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-slate-300">Direction</label>
                    <select
                      value={direction}
                      onChange={(e) => setDirection(e.target.value as "outward" | "inward")}
                      className="w-full rounded border border-[#263248] bg-[#090d14] px-2.5 py-1.5 text-slate-100 focus:border-sky-400 focus:outline-none"
                    >
                      <option value="outward">outward</option>
                      <option value="inward">inward</option>
                    </select>
                  </div>
                </div>

                <div className="grid grid-cols-3 gap-3">
                  <div>
                    <label className="mb-1 block text-slate-300">Customer ID</label>
                    <input
                      value={customerId}
                      onChange={(e) => setCustomerId(e.target.value)}
                      required
                      className="w-full rounded border border-[#263248] bg-[#090d14] px-2.5 py-1.5 font-mono text-slate-100 focus:border-sky-400 focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-slate-300">KYC Tier</label>
                    <select
                      value={kycTier}
                      onChange={(e) => setKycTier(e.target.value)}
                      className="w-full rounded border border-[#263248] bg-[#090d14] px-2.5 py-1.5 text-slate-100 focus:border-sky-400 focus:outline-none"
                    >
                      <option value="1">Tier 1</option>
                      <option value="2">Tier 2</option>
                      <option value="3">Tier 3</option>
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block text-slate-300">Residency</label>
                    <input
                      value={residency}
                      onChange={(e) => setResidency(e.target.value)}
                      maxLength={4}
                      required
                      className="w-full rounded border border-[#263248] bg-[#090d14] px-2.5 py-1.5 font-mono text-slate-100 focus:border-sky-400 focus:outline-none"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-3 gap-3">
                  <div className="col-span-2">
                    <label className="mb-1 block text-slate-300">Beneficiary Name</label>
                    <input
                      value={benName}
                      onChange={(e) => setBenName(e.target.value)}
                      required
                      className="w-full rounded border border-[#263248] bg-[#090d14] px-2.5 py-1.5 text-slate-100 focus:border-sky-400 focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-slate-300">Country (ISO)</label>
                    <input
                      value={benCountry}
                      onChange={(e) => setBenCountry(e.target.value)}
                      maxLength={2}
                      required
                      className="w-full rounded border border-[#263248] bg-[#090d14] px-2.5 py-1.5 font-mono text-slate-100 focus:border-sky-400 focus:outline-none"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-3 gap-3">
                  <div>
                    <label className="mb-1 block text-slate-300">Amount</label>
                    <input
                      value={amount}
                      onChange={(e) => setAmount(e.target.value)}
                      required
                      className="w-full rounded border border-[#263248] bg-[#090d14] px-2.5 py-1.5 font-mono text-slate-100 focus:border-sky-400 focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-slate-300">Currency</label>
                    <select
                      value={currency}
                      onChange={(e) => setCurrency(e.target.value)}
                      className="w-full rounded border border-[#263248] bg-[#090d14] px-2.5 py-1.5 font-mono text-slate-100 focus:border-sky-400 focus:outline-none"
                    >
                      {CURRENCIES.map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block text-slate-300">Purpose Code</label>
                    <select
                      value={purposeCode}
                      onChange={(e) => setPurposeCode(e.target.value)}
                      className="w-full rounded border border-[#263248] bg-[#090d14] px-2.5 py-1.5 font-mono text-slate-100 focus:border-sky-400 focus:outline-none"
                    >
                      {PURPOSES.map((p) => (
                        <option key={p} value={p}>
                          {p}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div>
                  <label className="mb-1 block text-slate-300">
                    Supporting Documents (comma-separated)
                  </label>
                  <input
                    value={documents}
                    onChange={(e) => setDocuments(e.target.value)}
                    className="w-full rounded border border-[#263248] bg-[#090d14] px-2.5 py-1.5 font-mono text-slate-100 focus:border-sky-400 focus:outline-none"
                  />
                </div>

                <div className="flex items-center gap-2">
                  <input
                    id="is-new-ben"
                    type="checkbox"
                    checked={benIsNew}
                    onChange={(e) => setBenIsNew(e.target.checked)}
                    className="h-3.5 w-3.5 rounded border-slate-600 bg-[#090d14]"
                  />
                  <label htmlFor="is-new-ben" className="text-slate-300">
                    First-time / new beneficiary
                  </label>
                </div>

                <div>
                  <label className="mb-1 block text-slate-300">
                    Remittance Notes (untrusted customer text)
                  </label>
                  <textarea
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    rows={2}
                    className="w-full rounded border border-[#263248] bg-[#090d14] px-2.5 py-1.5 text-slate-100 focus:border-sky-400 focus:outline-none"
                  />
                </div>

                <Button type="submit" disabled={!apiKey || submitting} className="w-full">
                  <Play className="h-3.5 w-3.5" />
                  <span>{submitting ? "Evaluating..." : "Run Compliance Audit"}</span>
                </Button>
              </form>
            ) : (
              <form onSubmit={handlePlainSubmit} className="space-y-3 text-xs">
                <div>
                  <label htmlFor="plain-transfer" className="mb-1 block text-slate-300">
                    Describe the transfer in plain English
                  </label>
                  <textarea
                    id="plain-transfer"
                    value={plainText}
                    onChange={(e) => setPlainText(e.target.value)}
                    rows={6}
                    required
                    className="w-full rounded border border-[#263248] bg-[#090d14] p-3 text-xs leading-relaxed text-slate-100 focus:border-sky-400 focus:outline-none"
                  />
                </div>
                <Button type="submit" disabled={!apiKey || submitting} className="w-full">
                  <Sparkles className="h-3.5 w-3.5" />
                  <span>{submitting ? "Extracting & Auditing..." : "Extract & Audit Transfer"}</span>
                </Button>
              </form>
            )}
          </CardContent>
        </Card>

        <Card className="lg:col-span-6">
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle>Audit Decision & Execution Trace</CardTitle>
            {result ? (
              <Link
                href={`/case?id=${result.case_id}`}
                className="inline-flex items-center gap-1 text-xs font-medium text-sky-300 hover:underline"
              >
                <span>Open Case File</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            ) : null}
          </CardHeader>
          <CardContent className="space-y-4">
            {submitting ? (
              <div className="space-y-3">
                <Skeleton className="h-14 w-full" />
                <Skeleton className="h-24 w-full" />
                <Skeleton className="h-24 w-full" />
              </div>
            ) : !result ? (
              <EmptyState
                title="No audit run yet"
                description="Submit a transfer on the left to inspect verdict, normalized INR/USD amounts, rule citations, and animated step trace."
              />
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[#1f293d] bg-[#0d131d] p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <VerdictBadge verdict={result.verdict} />
                    <TierBadge tier={result.tier} />
                    <Badge className="border-slate-700 bg-slate-800 font-mono text-slate-200 tabular-nums">
                      Risk {result.risk_score}/100
                    </Badge>
                    {result.degraded ? (
                      <Badge className="border-amber-500/35 bg-amber-500/15 text-amber-200">
                        Degraded ({result.degraded_reason})
                      </Badge>
                    ) : null}
                  </div>
                  <div className="font-mono text-[11px] text-slate-400 tabular-nums">
                    {formatInrAmount(result.decision.amount_inr)} ({result.llm_calls} LLM calls,{" "}
                    {result.latency_ms.toFixed(1)} ms)
                  </div>
                </div>

                <div className="rounded-md border border-[#1f293d] bg-[#0d131d] p-3 text-xs">
                  <p className="font-medium text-slate-100">{result.explanation.summary}</p>
                  <ul className="mt-2 space-y-1 text-slate-300">
                    {result.explanation.reasons.map((r, idx) => (
                      <li key={`${r.rule_id}-${idx}`}>
                        <span className="font-mono text-sky-300">[{r.rule_id}]</span> {r.text}
                      </li>
                    ))}
                  </ul>
                </div>

                <div>
                  <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Execution Trace
                  </h3>
                  <TraceTimeline steps={result.trace} animated />
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
