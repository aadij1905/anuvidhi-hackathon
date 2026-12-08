"use client";
import { useState } from "react";
import { bizId, decide, get, inr, post } from "@/lib/api";
import { Button, Card, ErrorNote, JsonView, Kpi, useData } from "@/components/ui";

const download = (name: string, value: unknown) => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: "application/json" }));
  a.download = name;
  a.click();
};

export default function Returns() {
  const { data: dash } = useData(() => get(`/businesses/${bizId()}/dashboard`), []);
  const period = dash?.period;
  const { data, error, reload } = useData(() => (period ? get(`/returns/${bizId()}/${period}`) : Promise.resolve(null)), [period]);
  const [tab, setTab] = useState<"GSTR1" | "GSTR3B">("GSTR3B");
  const [busy, setBusy] = useState(false);
  const prepare = async () => { setBusy(true); try { await post(`/returns/${bizId()}/${period}/prepare`); } finally { setBusy(false); reload(); } };
  const submit = async (d: "APPROVE" | "REJECT") => { setBusy(true); try { await decide(data.pending_approval.id, d, d === "APPROVE" ? "SUBMIT" : "REJECT"); } finally { setBusy(false); reload(); } };

  const g3 = data?.drafts?.GSTR3B;
  const s = data?.summary ?? (g3 && { parity_ok: g3.parity_ok, net_payable: g3.net_payable, late_fee: g3.late_fee, interest: g3.interest });
  const pmt = g3?.json?.tx_pmt;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold text-brand-dark">Returns · {dash?.period_label}</h1>
        <div className="flex gap-2">
          <Button variant="outline" onClick={prepare} disabled={busy || !period} data-testid="prepare">Prepare GSTR-1 &amp; 3B</Button>
          {data?.pending_approval && <>
            <Button onClick={() => submit("APPROVE")} disabled={busy} data-testid="approve-close">Approve period close &amp; submit</Button>
            <Button variant="danger" onClick={() => submit("REJECT")} disabled={busy}>Send back</Button>
          </>}
        </div>
      </div>
      <ErrorNote error={error} />
      {!g3 && <Card><p className="text-sm text-stone-500">No draft yet. “Prepare” builds both returns from validated invoices and the reconciled 2B, then pauses for your approval before anything is submitted (MockPortal only).</p></Card>}
      {g3 && (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
            <Kpi label="1 vs 3B parity" value={s.parity_ok ? "✅ Green" : "❌ Mismatch"} tone={s.parity_ok ? "good" : "risk"} testId="parity" />
            <Kpi label="Net GST payable (cash)" value={inr(s.net_payable)} testId="net-payable" />
            <Kpi label="Late fee" value={inr(s.late_fee)} sub={`due ${data.summary?.due_date ?? dash?.due_dates?.GSTR3B}`} />
            <Kpi label="Interest (18% p.a.)" value={inr(s.interest)} />
            <Kpi label="Status" value={g3.status} sub={g3.arn ? `ARN ${g3.arn}` : "awaiting CA approval"} tone={g3.arn ? "good" : "default"} testId="return-status" />
          </div>
          {pmt && (
            <Card title="Net payable breakdown (head-wise ITC set-off)">
              <table className="w-full text-sm num">
                <thead className="text-left text-xs uppercase text-stone-500"><tr><th>Head</th><th className="text-right">Output tax</th><th className="text-right">ITC used</th><th className="text-right">Cash payable</th><th className="text-right">ITC carried forward</th></tr></thead>
                <tbody>{["igst", "cgst", "sgst"].map((h) => (
                  <tr key={h} className="border-t border-stone-100"><td className="py-1 uppercase">{h}</td><td className="text-right">{inr(pmt.liability[h], true)}</td><td className="text-right">{inr(pmt.itc_used[h], true)}</td><td className="text-right font-semibold">{inr(pmt.cash[h], true)}</td><td className="text-right">{inr(pmt.carry_forward[h], true)}</td></tr>))}</tbody>
              </table>
              {data.summary?.parity && (
                <p className="mt-3 text-xs text-stone-500">Parity: {Object.entries(data.summary.parity).map(([k, v]: any) => `${k} ${inr(v.gstr1)} vs ${inr(v.gstr3b)} ${v.ok ? "✓" : "✗"}`).join(" · ")}</p>)}
            </Card>)}
          <Card title={
            <div className="flex gap-2">{(["GSTR1", "GSTR3B"] as const).map((t) => (
              <button key={t} onClick={() => setTab(t)} className={`rounded-full px-3 py-1 text-sm ${tab === t ? "bg-brand text-white" : "bg-stone-100"}`}>{t === "GSTR1" ? "GSTR-1" : "GSTR-3B"} JSON</button>))}</div>}
            right={data.drafts[tab] && <Button variant="outline" onClick={() => download(`${tab}_${period}.json`, data.drafts[tab].json)}>Download JSON</Button>}>
            {data.drafts[tab] ? <JsonView value={data.drafts[tab].json} /> : null}
          </Card>
        </>
      )}
    </div>
  );
}
