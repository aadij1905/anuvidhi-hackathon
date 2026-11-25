"use client";
import { useState } from "react";
import { BIZ, decide, get, inr, post } from "@/lib/api";
import { Button, Card, ErrorNote, useData } from "@/components/ui";

export default function Eway() {
  const { data: ledger, error } = useData(() => get(`/businesses/${BIZ}/ledger`), [], 4000);
  const { data: bills, reload: reloadBills } = useData(() => get(`/eway`), [], 4000);
  const { data: pending, reload: reloadPending } = useData(() => get(`/approvals?status=PENDING`), [], 2500);
  const [form, setForm] = useState<Record<number, { vehicle_no: string; to_pin: string }>>({});
  const [msg, setMsg] = useState<string | null>(null);
  const done = new Set((bills ?? []).map((b: any) => b.invoice_id));
  const needs = (ledger?.invoices ?? []).filter((i: any) => i.direction === "SALE" && i.status === "VALIDATED" &&
    (i.validation_issues ?? []).some((x: any) => x.code === "EWAY_REQUIRED") && !done.has(i.id));
  const drafts = (pending ?? []).filter((a: any) => a.action_type === "EWAY");

  const draft = async (id: number) => {
    const f = form[id] ?? { vehicle_no: "", to_pin: "" };
    try { await post(`/eway/${id}/draft`, f); setMsg("Draft created, approve it below."); } catch (e) { setMsg(String(e)); }
    reloadPending();
  };
  const act = async (id: number, d: "APPROVE" | "REJECT") => { await decide(id, d, d === "APPROVE" ? "GENERATE" : "SKIP"); reloadPending(); reloadBills(); };

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-brand-dark">E-way bills</h1>
      <ErrorNote error={error} />
      {msg && <div className="rounded-lg bg-brand-light p-2 text-sm text-brand-dark">{msg}</div>}
      <Card title="Sales that need an e-way bill">
        {needs.length === 0 && <p className="text-sm text-stone-500">None pending. Sales above the threshold (₹50,000 inter-state; Punjab intra-state limit from config) appear here.</p>}
        <div className="space-y-2">{needs.map((i: any) => (
          <div key={i.id} className="flex flex-wrap items-center gap-2 border-b border-stone-100 pb-2 text-sm">
            <span className="w-64"><b>{i.invoice_no}</b> · {i.party_name} · {inr(i.total)}</span>
            <input placeholder="Vehicle no (PB10AB1234)" className="rounded border px-2 py-1" value={form[i.id]?.vehicle_no ?? ""}
              onChange={(e) => setForm({ ...form, [i.id]: { ...(form[i.id] ?? { to_pin: "" }), vehicle_no: e.target.value } })} />
            <input placeholder="Destination PIN" className="w-36 rounded border px-2 py-1" value={form[i.id]?.to_pin ?? ""}
              onChange={(e) => setForm({ ...form, [i.id]: { ...(form[i.id] ?? { vehicle_no: "" }), to_pin: e.target.value } })} />
            <Button onClick={() => draft(i.id)}>Draft</Button>
          </div>))}
        </div>
      </Card>
      {drafts.length > 0 && <Card title="Drafts awaiting approval">{drafts.map((a: any) => {
        const d = a.payload.draft;
        return (
          <div key={a.id} className="flex flex-wrap items-center gap-3 text-sm">
            <span>{d.invoice_no} · {d.vehicle_no} · {d.from_pin} → {d.to_pin} · <b>{d.distance_km} km</b> ({d.distance_source}) · valid <b>{d.validity_days} day(s)</b></span>
            <Button onClick={() => act(a.id, "APPROVE")}>Generate</Button><Button variant="danger" onClick={() => act(a.id, "REJECT")}>Cancel</Button>
          </div>);
      })}</Card>}
      <Card title="Generated (MockPortal)">
        <table className="w-full text-sm"><thead className="text-left text-xs uppercase text-stone-500"><tr><th>EWB no</th><th>Invoice</th><th>Vehicle</th><th>Route</th><th>Km</th><th>Valid until</th></tr></thead>
          <tbody>{(bills ?? []).map((b: any) => (
            <tr key={b.id} className="border-t border-stone-100"><td className="py-1 font-mono">{b.mock_ewb_no}</td><td>#{b.invoice_id}</td><td>{b.vehicle_no}</td><td>{b.from_pin} → {b.to_pin}</td><td>{b.distance_km}</td><td>{b.valid_until?.replace("T", " ")}</td></tr>))}</tbody></table>
      </Card>
    </div>
  );
}
