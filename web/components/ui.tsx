"use client";
import { ReactNode, useEffect, useState } from "react";

export function Card({ title, children, right, className = "" }: { title?: ReactNode; children: ReactNode; right?: ReactNode; className?: string }) {
  return (
    <section className={`rounded-xl border border-stone-200 bg-white shadow-sm ${className}`}>
      {title && (
        <header className="flex items-center justify-between border-b border-stone-100 px-4 py-3">
          <h2 className="font-semibold text-brand-dark">{title}</h2>
          {right}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function Button({ children, onClick, variant = "primary", disabled, className = "", ...rest }:
  { children: ReactNode; onClick?: () => void; variant?: "primary" | "outline" | "accent" | "danger"; disabled?: boolean; className?: string; [k: string]: any }) {
  const styles = {
    primary: "bg-brand text-white hover:bg-brand-dark",
    outline: "border border-brand text-brand hover:bg-brand-light",
    accent: "bg-brand-accent text-white hover:opacity-90",
    danger: "border border-red-300 text-red-700 hover:bg-red-50",
  }[variant];
  return (
    <button {...rest} disabled={disabled} onClick={onClick}
      className={`rounded-lg px-3 py-1.5 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${styles} ${className}`}>
      {children}
    </button>
  );
}

const CHIP: Record<string, string> = {
  VALIDATED: "bg-brand-light text-brand-dark", APPROVED: "bg-brand-light text-brand-dark", MATCHED: "bg-brand-light text-brand-dark",
  NEEDS_CLARIFICATION: "bg-amber-100 text-amber-800", PENDING: "bg-amber-100 text-amber-800", AMOUNT_MISMATCH: "bg-amber-100 text-amber-800",
  DRAFT: "bg-stone-100 text-stone-600", REJECTED: "bg-red-100 text-red-700", MISSING_IN_2B: "bg-red-100 text-red-700",
  MISSING_IN_BOOKS: "bg-sky-100 text-sky-800", SUBMITTED: "bg-brand text-white", BLOCK: "bg-red-100 text-red-700", WARN: "bg-amber-100 text-amber-800",
};

export function Chip({ children, tone }: { children: ReactNode; tone?: string }) {
  return <span className={`inline-block whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ${CHIP[tone ?? String(children)] ?? "bg-stone-100 text-stone-700"}`}>{children}</span>;
}

export function Kpi({ label, value, sub, tone = "default", testId }: { label: string; value: ReactNode; sub?: ReactNode; tone?: "default" | "risk" | "good"; testId?: string }) {
  const color = tone === "risk" ? "text-brand-accent" : tone === "good" ? "text-brand" : "text-stone-900";
  return (
    <div className="rounded-xl border border-stone-200 bg-white p-4 shadow-sm" data-testid={testId}>
      <div className="text-xs font-medium uppercase tracking-wide text-stone-500">{label}</div>
      <div className={`num mt-1 text-2xl font-semibold ${color}`}>{value}</div>
      {sub && <div className="mt-1 text-xs text-stone-500">{sub}</div>}
    </div>
  );
}

export function useData<T = any>(load: () => Promise<T>, deps: unknown[] = [], pollMs?: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    load().then((d) => live && (setData(d), setError(null))).catch((e) => live && setError(String(e)));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  useEffect(() => {
    if (!pollMs) return;
    const t = setInterval(() => setTick((x) => x + 1), pollMs);
    return () => clearInterval(t);
  }, [pollMs]);
  return { data, error, reload: () => setTick((x) => x + 1) };
}

export function ErrorNote({ error }: { error: string | null }) {
  if (!error) return null;
  return <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">API error: {error}. Is the backend running and seeded (<code>make seed</code>)?</div>;
}

export function JsonView({ value }: { value: unknown }) {
  return <pre className="max-h-[480px] overflow-auto rounded-lg bg-stone-900 p-3 text-xs leading-relaxed text-lime-100">{JSON.stringify(value, null, 2)}</pre>;
}
