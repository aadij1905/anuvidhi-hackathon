"use client";
import { useState } from "react";
import { bizId, decide, get, inr, post } from "@/lib/api";
import { Button, Card, Chip, ErrorNote, Kpi, useData } from "@/components/ui";

const CATS: [string, string][] = [
  ["MISSING_IN_2B", "Missing in GSTR-2B (supplier not filed)"], ["AMOUNT_MISMATCH", "Amount mismatch"],
  ["MISSING_IN_BOOKS", "In 2B, missing in books"], ["MATCHED", "Matched"],
];

export default function Reconciliation() {
  const { data: dash } = useData(() => get(`/businesses/${bizId()}/dashboard`), []);
  const period = dash?.period;
  const { data, error, reload } = useData(() => (period ? get(`/recon/${bizId()}/${period}`) : Promise.resolve(null)), [period]);
  const { data: pending, reload: reloadPending } = useData(() => get(`/approvals?status=PENDING&business_id=${bizId()}`), [], 3000);
  const [busy, setBusy] = useState(false);
  const nudge = pending?.find((a: any) => a.action_type === "SUPPLIER_NUDGE");
  const run = async () => { setBusy(true); try { await post(`/recon/${bizId()}/${period}/run`); } finally { setBusy(false); reload(); reloadPending(); } };
  const send = async () => { setBusy(true); try { await decide(nudge.id, "APPROVE", "SEND"); } finally { setBusy(false); reloadPending(); } };
  const s = data?.summary;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold text-brand-dark">ITC reconciliation · {dash?.period_label}</h1>
        <div className="flex gap-2">
          <Button onClick={run} disabled={busy || !period} data-testid="run-recon">Run reconciliation</Button>
          <Button variant="accent" onClick={send} disabled={busy || !nudge} data-testid="send-nudges"
            title={nudge ? "Approves the pending supplier-nudge approval" : "Run reconciliation first"}>
            Send nudges{nudge ? ` (${nudge.payload.nudges.length})` : ""}
          </Button>
        </div>
      </div>
      <ErrorNote error={error} />
      {!s && <Card><p className="text-sm text-stone-500">No reconciliation yet for this period. Click “Run reconciliation” (the weekly cron also runs it every Monday 09:00).</p></Card>}
      {s && (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Kpi label="ITC at risk" value={inr(s.itc_at_risk)} tone="risk" sub={`${s.suppliers_at_risk.length} suppliers: ${s.suppliers_at_risk.join(", ")}`} testId="recon-risk" />
            <Kpi label="Eligible ITC" value={inr(s.eligible_itc)} tone="good" sub={`${s.counts.MATCHED} matched`} />
            <Kpi label="Mismatch shortfall" value={inr(s.mismatch_at_risk)} sub={`${s.counts.AMOUNT_MISMATCH} bill(s)`} />
            <Kpi label="Claimable, not booked" value={inr(s.unclaimed_in_2b)} sub={`${s.counts.MISSING_IN_BOOKS} bill(s) in 2B`} />
          </div>
          {CATS.map(([cat, title]) => {
            const rows = data.results.filter((r: any) => r.category === cat);
            return (
              <Card key={cat} title={<span className="flex items-center gap-2">{title} <Chip tone={cat}>{rows.length}</Chip></span>}>
                {rows.length === 0 ? <p className="text-sm text-stone-400">None</p> : (
                  <table className="w-full text-sm">
                    <thead className="text-left text-xs uppercase text-stone-500"><tr><th>Party</th><th>Bill</th><th className="text-right">Books GST</th><th className="text-right">2B GST</th><th className="text-right">ITC at risk</th><th>Note</th></tr></thead>
                    <tbody>{rows.map((r: any) => (
                      <tr key={r.id} className="border-t border-stone-100">
                        <td className="py-1">{r.detail.party}</td><td className="font-mono text-xs">{r.detail.invoice_no}</td>
                        <td className="num text-right">{inr(r.detail.books_tax)}</td><td className="num text-right">{inr(r.detail.gstr2b_tax)}</td>
                        <td className="num text-right font-medium text-brand-accent">{r.itc_at_risk ? inr(r.itc_at_risk) : "—"}</td>
                        <td className="text-xs text-stone-500">{r.detail.awaiting ? `supplier can still file until ${r.detail.supplier_due}` : r.detail.match === "fuzzy" ? "fuzzy match" : ""}</td>
                      </tr>))}</tbody>
                  </table>)}
              </Card>
            );
          })}
        </>
      )}
    </div>
  );
}
