import { CaseDetailClient } from "@/components/case-detail-client";

export function generateStaticParams() {
  return [{ id: "1" }, { id: "preview" }];
}

export default async function CaseDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <CaseDetailClient caseId={id} />;
}
