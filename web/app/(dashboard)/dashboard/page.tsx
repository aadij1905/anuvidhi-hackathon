"use client";
import { Fragment, useState } from "react";
import { bizId, get, inr, mediaUrl } from "@/lib/api";
import { Card, Chip, ErrorNote, Kpi, useData } from "@/components/ui";

const DUE_LABEL: Record<string, string> = {
  IFF_M1: "IFF (month 1)", IFF_M2: "IFF (month 2)", PMT06_M1: "PMT-06 (month 1)", PMT06_M2: "PMT-06 (month 2)",
  GSTR1: "GSTR-1 (quarter)", GSTR3B: "GSTR-3B (quarter)",
};

export default function Dashboard() {
  const { data: d, error } = useData(() => get(`/businesses/${bizId()}/dashboard`), [], 5000);
  const { data: ledger } = useData(() => get(`/businesses/${bizId()}/ledger`), [], 5000);
  const { data: tds } = useData(() => get(`/tds/${bizId()}`), []);
  const [open, setOpen] = useState<number | null>(null);
  const [filter, setFilter] = useState("ALL");
  if (error) return <ErrorNote error={error} />;
  if (!d) return <div className="text-stone-500">Loading…</div>;
  const unreg = d.business.scheme === "UNREGISTERED";
  const days = Math.round((new Date(d.next_due_date).getTime() - new Date(d.today).getTime()) / 86400000);
  const invs = (ledger?.invoices ?? []).filter((i: any) => filter === "ALL" || i.direction === filter || (filter === "ISSUES" && i.status !== "VALIDATED"));

  return (
    <div className="space-y-5">
      <div>
        <h1>{d.business.name}</h1>
        <p className="text-sm text-stone-500">{unreg ? "Not GST-registered" : `GSTIN ${d.business.gstin} · ${d.business.filing_frequency}`} · {d.period_label} ({d.period}) · today {d.today}</p>
      </div>
      {unreg ? (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Kpi label="Bills this period" value={d.invoices} sub={`${d.needs_attention} need attention`} testId="kpi-invoices" />
          <Kpi label="Sales" value={inr(d.sales_total)} tone="good" />
          <Kpi label="Purchases" value={inr(d.purchases_total)} />
          <Kpi label="Turnover vs ₹20 lakh limit" value={d.annual_turnover == null ? "—" : `${Math.round((100 * d.annual_turnover) / d.registration_limit)}%`}
            sub="registration due above it (CGST Act s.22(1))" tone={(d.annual_turnover ?? 0) > d.registration_limit ? "risk" : "default"} />
        </div>
      ) : (
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Kpi label="Invoices this period" value={d.invoices} sub={`${d.needs_attention} need attention`} testId="kpi-invoices" />
        <Kpi label="ITC available (in 2B)" value={inr(d.itc_available)} tone="good" />
        <Kpi label="ITC at risk" value={inr(d.itc_at_risk)} tone="risk" sub="suppliers past filing date" testId="kpi-risk" />
        <Kpi label="Est. net GST payable" value={inr(d.net_payable)} sub={`output ${inr(d.output_tax)}`} />
        <Kpi label="Next due" value={`${days} days`} sub={`${DUE_LABEL[d.next_due] ?? d.next_due} · ${d.next_due_date}`} tone={days <= 3 ? "risk" : "default"} />
      </div>
      )}

      <Card title="Ledger" right={
        <div className="flex gap-1 text-xs">
          {["ALL", "SALE", "PURCHASE", "ISSUES"].map((f) => (
            <button key={f} onClick={() => setFilter(f)} className={`rounded-full px-2 py-1 ${filter === f ? "bg-brand text-white" : "bg-stone-100"}`}>{f}</button>
          ))}
        </div>}>
        <div className="overflow-x-auto">
          <table className="w-full text-sm" data-testid="ledger">
            <thead className="text-left text-xs uppercase text-stone-500">
              <tr><th className="py-2">Date</th><th>Bill no</th><th>Party</th><th>Type</th><th className="text-right">Taxable</th><th className="text-right">GST</th><th className="text-right">Total</th><th>Source</th><th>Status</th><th>Issues</th></tr>
            </thead>
            <tbody>
              {invs.slice().reverse().map((i: any) => (
                <Fragment key={i.id}>
                  <tr className="cursor-pointer border-t border-stone-100 hover:bg-stone-50" onClick={() => setOpen(open === i.id ? null : i.id)}>
                    <td className="py-1.5 whitespace-nowrap">{i.invoice_date}</td>
                    <td className="whitespace-nowrap font-mono text-xs"><a href={`/invoice/${i.id}`} onClick={(e) => e.stopPropagation()} className="text-brand hover:underline" title="View / print">{i.invoice_no}</a></td>
                    <td className="max-w-[180px] truncate">{i.party_name}</td>
                    <td>{i.direction === "SALE" ? "Sale" : "Purchase"}</td>
                    <td className="num text-right">{inr(i.taxable_value)}</td>
                    <td className="num text-right">{inr(i.cgst + i.sgst + i.igst)}</td>
                    <td className="num text-right">{inr(i.total)}</td>
                    <td className="text-xs capitalize text-stone-500">{String(i.source ?? "").toLowerCase()}</td>
                    <td><Chip>{i.status}</Chip></td>
                    <td className="space-x-1">{(i.validation_issues ?? []).map((x: any) => <Chip key={x.code} tone={x.overridden ? "DRAFT" : x.severity}>{x.code}</Chip>)}</td>
                  </tr>
                  {open === i.id && (
                    <tr className="bg-stone-50"><td colSpan={10} className="p-3 text-xs">
                      <div className="flex flex-wrap gap-4">
                        {i.source_uri && !i.source_uri.endsWith(".wav") && !i.source_uri.endsWith(".pdf") && (
                          // eslint-disable-next-line @next/next/no-img-element
                          <img src={mediaUrl(i.source_uri)} alt="" className="max-h-64 rounded border" />)}
                        <div className="space-y-1">
                          <div>HSN {i.hsn} · {i.description} · {i.qty} {i.unit} · rate {i.rate}% · POS {i.place_of_supply ?? "—"} · GSTIN {i.party_gstin ?? "B2C"}</div>
                          <div>CGST {inr(i.cgst, true)} · SGST {inr(i.sgst, true)} · IGST {inr(i.igst, true)}</div>
                          {(i.validation_issues ?? []).map((x: any) => <div key={x.code}>• <b>{x.code}</b> {x.message_en}{x.overridden ? " (kept by owner)" : ""}</div>)}
                          {i.source_uri && <a className="text-brand underline" target="_blank" href={mediaUrl(i.source_uri)}>open source file</a>}
                        </div>
                      </div>
                    </td></tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Due dates this quarter">
          <ul className="space-y-1 text-sm">
            {Object.entries(d.due_dates).map(([k, v]: any) => (
              <li key={k} className="flex justify-between"><span>{DUE_LABEL[k] ?? k}</span><span className={`num ${v < d.today ? "text-stone-400" : ""}`}>{v}</span></li>
            ))}
          </ul>
        </Card>
        <Card title="TDS mapping (IT Act 2025, display only)">
          <table className="w-full text-xs">
            <thead className="text-left text-stone-500"><tr><th>Party</th><th>Section</th><th className="text-right">Amount</th><th>Applies?</th></tr></thead>
            <tbody>{(tds ?? []).slice(0, 6).map((r: any) => (
              <tr key={r.party + r.nature} className="border-t border-stone-100"><td className="py-1">{r.party}</td><td title={r.note}>{r.section} <span className="text-stone-400">(old {r.old_section})</span></td><td className="num text-right">{inr(r.amount)}</td><td>{r.applicable ? "Yes" : "No"}</td></tr>
            ))}</tbody>
          </table>
          <p className="mt-2 text-xs text-stone-500">Thresholds are config; verify against the Act. No TDS filing happens here.</p>
        </Card>
      </div>
    </div>
  );
}
