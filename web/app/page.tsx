"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";

export default function HomePage() {
  const router = useRouter();

  useEffect(() => {
    router.replace("/console");
  }, [router]);

  return (
    <div className="flex min-h-[50vh] items-center justify-center text-xs text-slate-400">
      Redirecting to{" "}
      <Link href="/console" className="ml-1 text-sky-400 underline">
        /console
      </Link>
      ...
    </div>
  );
}
