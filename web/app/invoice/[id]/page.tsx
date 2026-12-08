"use client";
import { useParams } from "next/navigation";
import { useState } from "react";
import { get, inr, mediaUrl } from "@/lib/api";
import { Button, ErrorNote, useData } from "@/components/ui";

/** Printable bill + e-way bill. "Download PDF" is the browser's own Print → Save as PDF. */
export default function InvoiceView() {
  const { id } = useParams<{ id: string }>();
  const { data: inv, error } = useData<any>(() => get(`/invoices/${id}`), [id]);
  const { data: all } = useData<any[]>(() => get("/businesses"), []);
  const [driver, setDriver] = useState("+91");
  if (error) return <ErrorNote error={error} />;
  if (!inv) return <p className="text-sm text-stone-500">Loading…</p>;

  const biz = (all ?? []).find((b) => b.id === inv.business_id);
  const sale = inv.direction === "SALE";
  const bos = sale && biz?.scheme === "COMPOSITION"; // section 31(3)(c) / rule 49: bill of supply, no tax
  // What rule 46 (tax invoice) / rule 49 (bill of supply) needs that this app has not recorded yet
  const missing = sale ? [
    !biz?.address && "your business address (rule 46(a))",
    inv.party_gstin ? "the buyer's address (rule 46(d))"
      : (inv.taxable_value ?? 0) >= 50000 && "buyer's name, address and delivery address with State name and code (rule 46(e))",
    !inv.hsn && "HSN code (rule 46(g))",
    (inv.qty == null || !inv.unit) && "quantity and unit (rule 46(i))",
  ].filter(Boolean) as string[] : [];
  const seller = sale ? { name: biz?.name, gstin: biz?.gstin } : { name: inv.party_name, gstin: inv.party_gstin };
  const buyer = sale ? { name: inv.party_name, gstin: inv.party_gstin } : { name: biz?.name, gstin: biz?.gstin };
  const ewb = inv.eway_bill;
  const date = (d: string) => new Date(d).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });

  const driverText = ewb && [
    `E-way bill ${ewb.mock_ewb_no} (DEMO, MockPortal: not valid for transport)`,
    `Vehicle: ${ewb.vehicle_no}`, `From PIN ${ewb.from_pin} to PIN ${ewb.to_pin} (${ewb.distance_km} km)`,
    `Valid until: ${ewb.valid_until.replace("T", " ")}`,
    `Bill: ${inv.invoice_no} dated ${date(inv.invoice_date)}, ${inv.party_name}, ${inr(inv.total, true)}`,
    `Goods: ${inv.description ?? ""} × ${inv.qty ?? ""} ${inv.unit ?? ""}`,
  ].join("\n");
  const digits = driver.replace(/\D/g, "");
  const waLink = (text: string) => `https://wa.me/${digits.length >= 10 ? digits : ""}?text=${encodeURIComponent(text)}`;

  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <div className="flex flex-wrap items-center gap-2 print:hidden">
        <Button onClick={() => window.print()}>🖨️ Print / Save as PDF</Button>
        {inv.source_uri && <a href={mediaUrl(inv.source_uri)} target="_blank" rel="noreferrer" className="text-sm text-brand underline">View original photo / PDF</a>}
      </div>

      <article className="rounded-xl border border-stone-300 bg-white p-6 text-sm print:border-0 print:p-0">
        <header className="flex flex-wrap items-start justify-between gap-4 border-b border-stone-200 pb-3">
          <div>
            <div className="text-lg font-bold">{seller.name ?? "—"}</div>
            {sale && biz?.address && <div className="text-stone-600">{biz.address}</div>}
            <div className="text-stone-600">GSTIN: {seller.gstin ?? "—"}</div>
          </div>
          <div className="text-right">
            <div className="text-lg font-bold uppercase tracking-wide text-brand-dark">{bos ? "Bill of Supply" : sale ? "Tax Invoice" : "Purchase bill (as received)"}</div>
            <div>No. <b className="font-mono">{inv.invoice_no ?? "—"}</b></div>
            <div>Date: {inv.invoice_date ? date(inv.invoice_date) : "—"}</div>
          </div>
        </header>

        <section className="grid gap-4 border-b border-stone-200 py-3 sm:grid-cols-2">
          <div><div className="text-xs uppercase text-stone-500">Bill to</div><div className="font-medium">{buyer.name ?? "—"}</div>
            <div className="text-stone-600">GSTIN: {buyer.gstin ?? "Unregistered"}</div></div>
          <div><div className="text-xs uppercase text-stone-500">Place of supply (state code)</div><div>{inv.place_of_supply ?? "—"}</div></div>
        </section>

        <table className="mt-3 w-full">
          <thead className="border-b border-stone-200 text-left text-xs uppercase text-stone-500">
            <tr><th className="py-1">Description</th><th>HSN</th><th className="text-right">Qty</th><th className="text-right">Rate ₹</th><th className="text-right">Taxable ₹</th></tr>
          </thead>
          <tbody>
            <tr className="border-b border-stone-100">
              <td className="py-2">{inv.description ?? "—"}</td><td className="font-mono">{inv.hsn ?? "—"}</td>
              <td className="num text-right">{inv.qty ?? "—"} {inv.unit ?? ""}</td>
              <td className="num text-right">{inv.unit_price != null ? inr(inv.unit_price, true) : "—"}</td>
              <td className="num text-right">{inr(inv.taxable_value, true)}</td>
            </tr>
          </tbody>
        </table>
        <div className="ml-auto mt-3 w-full max-w-xs space-y-1">
          {bos ? <p className="text-xs text-stone-500">No GST charged: supplier is in the composition scheme (CGST Act section 10(4)).</p> : <>
          {inv.igst ? <Row k={`IGST @ ${inv.rate}%`} v={inr(inv.igst, true)} /> : <>
            <Row k={`CGST @ ${(inv.rate ?? 0) / 2}%`} v={inr(inv.cgst, true)} /><Row k={`SGST @ ${(inv.rate ?? 0) / 2}%`} v={inr(inv.sgst, true)} /></>}
          {inv.cess ? <Row k="Cess" v={inr(inv.cess, true)} /> : null}</>}
          <div className="flex justify-between border-t border-stone-300 pt-1 text-base font-bold"><span>Total</span><span className="num">{inr(inv.total, true)}</span></div>
        </div>
        {sale && <div className="mt-6 text-right text-xs text-stone-500">For {seller.name}<br /><br />Authorised signatory (rule 46(q))</div>}
        <p className="mt-4 text-[11px] text-stone-400">Generated by Anuviddhi from the recorded bill. Check it against your books before sharing.</p>
      </article>

      {missing.length > 0 && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800 print:hidden">
          Before this is a complete {bos ? "bill of supply (rule 49)" : "tax invoice (rule 46)"}, add: {missing.join("; ")}.
        </div>
      )}

      {ewb && (
        <article className="rounded-xl border-2 border-dashed border-brand-accent bg-orange-50 p-6 text-sm print:break-before-page">
          <div className="mb-2 rounded bg-brand-accent px-2 py-1 text-center text-xs font-bold uppercase text-white">
            Demo only: generated by MockPortal, not by the government e-way bill system. Not valid for transport.
          </div>
          <div className="text-lg font-bold">E-way bill {ewb.mock_ewb_no}</div>
          <div className="mt-2 grid gap-1 sm:grid-cols-2">
            <Row k="Vehicle" v={ewb.vehicle_no} /><Row k="Valid until" v={ewb.valid_until.replace("T", " ")} />
            <Row k="From PIN" v={ewb.from_pin} /><Row k="To PIN" v={ewb.to_pin} />
            <Row k="Distance" v={`${ewb.distance_km} km`} /><Row k="Bill" v={inv.invoice_no} />
          </div>
          <div className="mt-4 flex flex-wrap items-center gap-2 print:hidden">
            <label className="text-xs text-stone-600" htmlFor="drv">Driver&apos;s WhatsApp</label>
            <input id="drv" value={driver} onChange={(e) => setDriver(e.target.value)} className="w-44 rounded border px-2 py-1" />
            <a href={waLink(driverText)} target="_blank" rel="noreferrer"
              className="rounded-lg bg-[#25D366] px-3 py-1.5 text-sm font-medium text-white hover:opacity-90">Send to driver on WhatsApp</a>
          </div>
          <p className="mt-2 text-xs text-stone-500 print:hidden">Opens WhatsApp with the e-way bill details typed in; you press send. Leave just &quot;+91&quot; to pick the contact in WhatsApp.</p>
        </article>
      )}
    </div>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return <div className="flex justify-between gap-4"><span className="text-stone-500">{k}</span><span className="num font-medium">{v}</span></div>;
}
