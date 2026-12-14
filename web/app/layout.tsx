import type { Metadata } from "next";
import { ApiAuthProvider } from "@/lib/auth-context";
import { AppShell } from "@/components/app-shell";
import "./globals.css";

export const metadata: Metadata = {
  title: "FinAudit Analyst Console",
  description: "Cross-border remittance compliance console, triage engine, and audit ledger.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className="dark h-full antialiased">
      <body className="min-h-full bg-[#090d14] text-slate-100">
        <ApiAuthProvider>
          <AppShell>{children}</AppShell>
        </ApiAuthProvider>
      </body>
    </html>
  );
}
