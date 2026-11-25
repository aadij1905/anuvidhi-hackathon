"use client";
import { get } from "@/lib/api";
import { Card, ErrorNote, useData } from "@/components/ui";

const ROWS: [string, string, string, (m: any, t: any) => string][] = [
  ["printed", "Printed bill field accuracy", "printed_field_accuracy", (m) => pct(m.printed_field_accuracy)],
  ["handwritten", "Handwritten field accuracy", "handwritten_field_accuracy", (m) => pct(m.handwritten_field_accuracy)],
  ["voice", "Voice: party + amount", "voice_party_amount_accuracy", (m) => pct(m.voice_party_amount_accuracy)],
  ["planted", "Planted-error catch rate", "planted_catch_rate", (m) => pct(m.planted_catch_rate)],
  ["itc_precision", "ITC match precision", "itc_precision", (m) => pct(m.itc_precision)],
  ["itc_recall", "ITC match recall", "itc_recall", (m) => pct(m.itc_recall)],
  ["time_to_log", "Time to log (max)", "time_to_log_max_s", (m) => `${m.time_to_log_max_s}s`],
];
const TARGET: Record<string, string> = { printed: "≥ 95%", handwritten: "≥ 85%", voice: "≥ 90%", planted: "100%", itc_precision: "≥ 98%", itc_recall: "≥ 98%", time_to_log: "< 15s" };
const pct = (x: number | null) => (x == null ? "—" : `${(x * 100).toFixed(1)}%`);

export default function Eval() {
  const { data: r, error } = useData(() => get("/eval/report"), []);
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-brand-dark">Evaluation</h1>
      {error && <ErrorNote error={error.includes("404") ? "No report yet: run `make eval`" : error} />}
      {r && (
        <>
          <p className="text-sm text-stone-500">Generated {r.generated_at} · DEMO_MODE={r.demo_mode} · cache: {r.cache_sources.recorded} recorded, {r.cache_sources.fixture} fixture</p>
          {r.caveat && <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">⚠️ {r.caveat}</div>}
          <Card title="Metrics vs targets">
            <table className="w-full text-sm" data-testid="metrics">
              <thead className="text-left text-xs uppercase text-stone-500"><tr><th className="py-1">Metric</th><th>Value</th><th>Target</th><th>Result</th></tr></thead>
              <tbody>{ROWS.map(([k, label, , fmt]) => (
                <tr key={k} className="border-t border-stone-100"><td className="py-1.5">{label}</td><td className="num">{fmt(r.metrics, r.targets)}</td><td>{TARGET[k]}</td><td>{r.pass[k] ? "✅ pass" : "❌ fail"}</td></tr>))}</tbody>
            </table>
            <p className="mt-2 text-xs text-stone-500">Recon category accuracy {pct(r.metrics.recon_category_accuracy)} · missing-in-books found: {r.metrics.missing_in_books_found.join(", ")}</p>
          </Card>
          <Card title="Planted-error checklist">
            <ul className="space-y-2 text-sm" data-testid="planted">{r.planted.map((p: any) => (
              <li key={p.id} className="flex gap-3"><span>{p.pass ? "✅" : "❌"}</span><div><b>{p.id}</b> expects {p.expect.join(" + ")} → caught {p.caught.join(", ")}
                {p.question && <div className="text-xs text-stone-500">asked: “{p.question}…”</div>}</div></li>))}</ul>
          </Card>
          <Card title="Per-bill extraction">
            <div className="max-h-80 overflow-auto"><table className="w-full text-xs"><thead className="text-left text-stone-500"><tr><th>Bill</th><th>Style</th><th>Fields OK</th><th>Wrong</th></tr></thead>
              <tbody>{r.extraction_rows.map((x: any) => (<tr key={x.key} className="border-t border-stone-100"><td className="py-0.5 font-mono">{x.key}</td><td>{x.style}</td><td>{x.fields_ok}/{x.fields}</td><td>{(x.wrong ?? []).join(", ") || x.error}</td></tr>))}</tbody></table></div>
          </Card>
        </>
      )}
    </div>
  );
}
