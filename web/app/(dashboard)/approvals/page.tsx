"use client";
import { useState } from "react";
import { bizId, decide, get, inr } from "@/lib/api";
import { Button, Card, Chip, ErrorNote, JsonView, useData } from "@/components/ui";

function Trace({ id }: { id: number }) {
  const { data: t } = useData(() => get(`/approvals/${id}/trace`), [id], 2000);
  if (!t) return null;
  const path: string[] = t.path ?? [];
  return (
    <div data-testid="trace">
      <div className="mb-2 font-mono text-xs text-stone-500">thread {t.thread_id}</div>
      <ol className="space-y-1">
        {path.map((n, i) => (
          <li key={i} className="flex items-center gap-2 text-sm">
            <span className="h-2 w-2 rounded-full bg-brand" />{n}
          </li>
        ))}
        {t.paused && (
          <li className="flex items-center gap-2 text-sm font-semibold text-brand-accent">
            <span className="h-2 w-2 animate-pulse rounded-full bg-brand-accent" />⏸ paused at {t.next.join(", ")} (interrupt)
          </li>
        )}
        {!t.paused && <li className="text-sm text-stone-500">■ finished</li>}
      </ol>
    </div>
  );
}

function Preview({ a }: { a: any }) {
  const p = a.payload;
  if (a.action_type === "SUPPLIER_NUDGE")
    return <div className="space-y-2">{p.nudges.map((n: any) => (
      <div key={n.party} className="rounded-lg border border-dashed border-brand-accent bg-orange-50 p-2 text-xs">
        <div className="font-semibold">To {n.party} ({n.phone}) · ITC {inr(n.itc)}</div>
        <div className="whitespace-pre-wrap">{n.text}</div>
      </div>))}</div>;
  if (a.action_type === "RETURN_SUBMIT") {
    const s = p.summary;
    return <div className="text-sm">Net payable <b>{inr(s.net_payable)}</b> · parity {s.parity_ok ? "✅" : "❌"} · late fee {inr(s.late_fee)} · interest {inr(s.interest)} · due {s.due_date}</div>;
  }
  if (a.action_type === "IMS_PUSH")
    return <div className="text-sm">{p.actions.filter((x: any) => x.action === "ACCEPT").length} ACCEPT, {p.actions.filter((x: any) => x.action === "PENDING").length} keep PENDING</div>;
  if (a.action_type === "EWAY") {
    const d = p.draft;
    return <div className="text-sm">{d.invoice_no} · {d.vehicle_no} · {d.from_pin} → {d.to_pin} · {d.distance_km} km · {d.validity_days} day(s)</div>;
  }
  const inv = p.invoice ?? {};
  return <div className="text-sm">{inv.direction} {inv.invoice_no} · {inv.party_name} · {inr(inv.total, true)} · rate {inv.rate}%</div>;
}

export default function Approvals() {
  const [status, setStatus] = useState("PENDING");
  const { data, error, reload } = useData(() => get(`/approvals?business_id=${bizId()}${status ? `&status=${status}` : ""}`), [status], 2500);
  const [sel, setSel] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const act = async (id: number, d: "APPROVE" | "REJECT", choice?: string) => {
    setBusy(true);
    try { await decide(id, d, choice); setSel(id); } finally { setBusy(false); reload(); }
  };
  const selected = data?.find((a: any) => a.id === sel);
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold text-brand-dark">Approvals</h1>
        <div className="flex gap-1 text-sm">{["PENDING", "APPROVED", "REJECTED", ""].map((s) => (
          <button key={s} onClick={() => setStatus(s)} className={`rounded-full px-3 py-1 ${status === s ? "bg-brand text-white" : "bg-stone-100"}`}>{s || "ALL"}</button>))}
        </div>
      </div>
      <ErrorNote error={error} />
      <div className="grid gap-4 lg:grid-cols-[1fr_340px]">
        <div className="space-y-3" data-testid="approval-list">
          {data?.length === 0 && <Card><div className="text-sm text-stone-500">Nothing here. Every external action (supplier messages, IMS, e-way, return filing) waits in this queue.</div></Card>}
          {data?.map((a: any) => (
            <Card key={a.id} className={sel === a.id ? "ring-2 ring-brand" : ""}
              title={<span className="flex items-center gap-2">#{a.id} {a.action_type} <Chip>{a.status}</Chip></span>}
              right={<button className="text-xs text-brand underline" onClick={() => setSel(a.id)}>graph trace</button>}>
              <p className="mb-2 whitespace-pre-wrap text-sm text-stone-700">{a.payload.question?.text_en?.slice(0, 400)}</p>
              <Preview a={a} />
              {a.status === "PENDING" ? (
                <div className="mt-3 flex flex-wrap gap-2">
                  {["CLARIFY", "RATE_FIX"].includes(a.action_type)
                    ? a.payload.question.options.map((o: any) => (
                      <Button key={o.id} disabled={busy} variant={o.id === "DISCARD" ? "danger" : "outline"} onClick={() => act(a.id, "APPROVE", o.id)}>{o.title}</Button>))
                    : <>
                      <Button disabled={busy} onClick={() => act(a.id, "APPROVE", a.payload.question.options[0].id)} data-testid={`approve-${a.id}`}>Approve: {a.payload.question.options[0].title}</Button>
                      <Button disabled={busy} variant="danger" onClick={() => act(a.id, "REJECT", "REJECT")}>Reject</Button>
                    </>}
                </div>
              ) : <div className="mt-2 text-xs text-stone-500">Decided by {a.decided_by} at {a.decided_at}</div>}
            </Card>
          ))}
        </div>
        <div className="lg:sticky lg:top-4 lg:self-start">
          <Card title="Graph trace">
            {sel ? <Trace id={sel} /> : <p className="text-sm text-stone-500">Pick an approval to see the LangGraph node path and where it paused.</p>}
            {selected && <details className="mt-3"><summary className="cursor-pointer text-xs text-stone-500">payload</summary><JsonView value={selected.payload} /></details>}
          </Card>
        </div>
      </div>
    </div>
  );
}
