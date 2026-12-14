"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { CaseDetailClient } from "@/components/case-detail-client";
import { Skeleton } from "@/components/ui/skeleton";

function CaseQueryInner() {
  const params = useSearchParams();
  const id = params.get("id") || "1";
  return <CaseDetailClient caseId={id} />;
}

export default function CaseFallbackPage() {
  return (
    <Suspense fallback={<Skeleton className="h-48 w-full" />}>
      <CaseQueryInner />
    </Suspense>
  );
}
