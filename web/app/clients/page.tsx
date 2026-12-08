"use client";
import { useRouter } from "next/navigation";
import { get, getSession, inr, setSession } from "@/lib/api";
import { Button, Card, Chip, ErrorNote, Kpi, useData } from "@/components/ui";

type Row = { business: any; invoices: number; needs_attention: number; pending_approvals: number;
  itc_at_risk?: number; net_payable?: number; next_due?: string; next_due_date?: string; returns?: string };

/** The CA's practice view: every client's quarter at a glance, the ones needing work first. */
export default function Clients() {
  const router = useRouter();
  const { data, error } = useData<{ period_label: string; clients: Row[] }>(() => get("/ca/clients"), [], 10000);
  if (error) return <ErrorNote error={error} />;
  if (!data) return <div className="text-stone-500">Loading…</div>;
  const rows = data.clients;
  const sum = (k: keyof Row) => rows.reduce((a, r) => a + (Number(r[k]) || 0), 0);
  const open = (b: any) => {
    const s = getSession();
    if (s) setSession({ ...s, ...b, token: s.token, ca: s.ca });
    router.push("/dashboard");
  };

  return (
    <div className="space-y-5">
      <div>
        <h1>Clients</h1>
        <p className="text-sm text-stone-500">{getSession()?.ca?.name ?? "Your practice"} · {data.period_label} · {rows.length} client{rows.length === 1 ? "" : "s"}</p>
      </div>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label="Waiting for your approval" value={sum("pending_approvals")} tone={sum("pending_approvals") ? "risk" : "default"} testId="ca-pending" />
        <Kpi label="Bills needing attention" value={sum("needs_attention")} />
        <Kpi label="ITC at risk across clients" value={inr(sum("itc_at_risk"))} tone="risk" />
        <Kpi label="Net GST payable (estimate)" value={inr(sum("net_payable"))} />
      </div>
      <Card title="All clients">
        <div className="overflow-x-auto">
          <table className="w-full text-sm" data-testid="clients">
            <thead><tr><th>Business</th><th>GSTIN</th><th className="text-right">Bills</th><th className="text-right">Needs attention</th>
              <th className="text-right">Approvals</th><th className="text-right">ITC at risk</th><th className="text-right">Net payable</th>
              <th>Returns</th><th>Next due</th><th /></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.business.id} className="border-t border-stone-100">
                  <td className="py-2.5 font-medium">{r.business.name}<div className="text-xs font-normal text-stone-500">{r.business.sub_type ?? r.business.business_type}</div></td>
                  <td className="font-mono text-xs">{r.business.gstin || <span className="font-sans text-stone-400">Not registered</span>}</td>
                  <td className="num text-right">{r.invoices}</td>
                  <td className="num text-right">{r.needs_attention || "—"}</td>
                  <td className="num text-right">{r.pending_approvals ? <Chip tone="PENDING">{`${r.pending_approvals} pending`}</Chip> : "—"}</td>
                  <td className="num text-right">{r.itc_at_risk == null ? "—" : inr(r.itc_at_risk)}</td>
                  <td className="num text-right">{r.net_payable == null ? "—" : inr(r.net_payable)}</td>
                  <td>{r.returns ? <Chip tone={r.returns}>{r.returns}</Chip> : <span className="text-xs text-stone-400">No GST returns</span>}</td>
                  <td className="whitespace-nowrap text-xs text-stone-500">{r.next_due_date ?? "—"}</td>
                  <td className="text-right"><Button variant="outline" onClick={() => open(r.business)}>Open</Button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-xs text-stone-500">Clients appear here when they enter your email at sign-up. Opening one switches every page to that client.</p>
      </Card>
    </div>
  );
}
