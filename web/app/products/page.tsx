"use client";
import { useState } from "react";
import { API, bizId, get, inr, post } from "@/lib/api";
import { Button, Card, Chip, ErrorNote, useData } from "@/components/ui";

type Product = { id: number; name: string; hsn: string | null; unit: string | null; price: number | null; stock: number; low_stock: number };
const UNITS = ["NOS", "PCS", "BAG", "KGS", "LTR", "MTR", "BOX", "SET"];
const input = "w-full rounded-lg border border-stone-300 px-2 py-1.5 text-sm focus:border-brand focus:outline-none";
const blank = { name: "", hsn: "", unit: "NOS", price: "", stock: "", low_stock: "" };

const body = (p: typeof blank) => ({ name: p.name.trim(), hsn: p.hsn.trim() || null, unit: p.unit,
  price: p.price === "" ? null : Number(p.price), stock: Number(p.stock || 0), low_stock: Number(p.low_stock || 0) });

async function send(method: "PUT" | "DELETE", path: string, data?: unknown) {
  const r = await fetch(API + path, { method, headers: { "Content-Type": "application/json" }, body: data ? JSON.stringify(data) : undefined });
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
}

export default function Products() {
  const { data, error, reload } = useData<Product[]>(() => get(`/businesses/${bizId()}/products`), [], 4000);
  const [f, setF] = useState(blank);
  const [edit, setEdit] = useState<{ id: number; v: typeof blank } | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const run = async (fn: () => Promise<unknown>) => { setMsg(null); try { await fn(); reload(); } catch (e) { setMsg(String(e).includes("422") ? "Check the details: HSN must be 4–8 digits, numbers can't be negative." : String(e)); } };
  const low = (data ?? []).filter((p) => p.stock <= p.low_stock);

  return (
    <div className="grid gap-4">
      <div>
        <h1 className="text-2xl font-bold text-brand-dark">Products &amp; stock</h1>
        <p className="text-sm text-stone-600">Stock goes down when a sale is logged and up when a purchase is logged, from WhatsApp or the simulator.</p>
      </div>
      <ErrorNote error={error} />
      {msg && <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{msg}</div>}
      {low.length > 0 && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
          ⚠️ Low stock: {low.map((p) => `${p.name} (${p.stock} ${p.unit ?? ""})`).join(", ")}
        </div>
      )}

      <Card title="Add a product">
        <form onSubmit={(e) => { e.preventDefault(); run(async () => { await post(`/businesses/${bizId()}/products`, body(f)); setF(blank); }); }}
          className="grid grid-cols-2 gap-2 sm:grid-cols-7">
          <input aria-label="Product name" required placeholder="Name" className={`${input} col-span-2`} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
          <input aria-label="HSN" placeholder="HSN" pattern="\d{4,8}" title="4 to 8 digits" className={input} value={f.hsn} onChange={(e) => setF({ ...f, hsn: e.target.value })} />
          <select aria-label="Unit" className={input} value={f.unit} onChange={(e) => setF({ ...f, unit: e.target.value })}>{UNITS.map((u) => <option key={u}>{u}</option>)}</select>
          <input aria-label="Price" type="number" min={0} placeholder="Price ₹" className={input} value={f.price} onChange={(e) => setF({ ...f, price: e.target.value })} />
          <input aria-label="Opening stock" type="number" min={0} placeholder="Stock" className={input} value={f.stock} onChange={(e) => setF({ ...f, stock: e.target.value })} />
          <Button type="submit">Add</Button>
        </form>
      </Card>

      <Card title={`Your products (${data?.length ?? 0})`}>
        {data && data.length === 0 ? <p className="text-sm text-stone-500">No products yet. Add what you sell above.</p> : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-sm">
              <thead className="text-left text-xs uppercase text-stone-500">
                <tr><th className="py-2">Name</th><th>HSN</th><th>Unit</th><th className="text-right">Price</th><th className="text-right">Stock</th><th className="text-right">Alert at</th><th /></tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {(data ?? []).map((p) => edit?.id === p.id ? (
                  <tr key={p.id}>
                    {(["name", "hsn"] as const).map((k) => <td key={k} className="py-1 pr-1"><input aria-label={k} className={input} value={edit.v[k]} onChange={(e) => setEdit({ ...edit, v: { ...edit.v, [k]: e.target.value } })} /></td>)}
                    <td className="pr-1"><select aria-label="Unit" className={input} value={edit.v.unit} onChange={(e) => setEdit({ ...edit, v: { ...edit.v, unit: e.target.value } })}>{UNITS.map((u) => <option key={u}>{u}</option>)}</select></td>
                    {(["price", "stock", "low_stock"] as const).map((k) => <td key={k} className="pr-1"><input aria-label={k} type="number" min={0} className={`${input} text-right`} value={edit.v[k]} onChange={(e) => setEdit({ ...edit, v: { ...edit.v, [k]: e.target.value } })} /></td>)}
                    <td className="whitespace-nowrap text-right"><Button onClick={() => run(async () => { await send("PUT", `/products/${p.id}`, body(edit.v)); setEdit(null); })}>Save</Button>{" "}
                      <Button variant="outline" onClick={() => setEdit(null)}>Cancel</Button></td>
                  </tr>
                ) : (
                  <tr key={p.id}>
                    <td className="py-2 font-medium">{p.name}</td>
                    <td className="num">{p.hsn ?? <span className="text-stone-400">not set</span>}</td>
                    <td>{p.unit}</td>
                    <td className="num text-right">{p.price == null ? "—" : inr(p.price)}</td>
                    <td className="num text-right">{p.stock <= p.low_stock ? <Chip tone="WARN">{p.stock}</Chip> : p.stock}</td>
                    <td className="num text-right text-stone-500">{p.low_stock}</td>
                    <td className="whitespace-nowrap text-right">
                      <Button variant="outline" onClick={() => setEdit({ id: p.id, v: { name: p.name, hsn: p.hsn ?? "", unit: p.unit ?? "NOS",
                        price: p.price == null ? "" : String(p.price), stock: String(p.stock), low_stock: String(p.low_stock) } })}>Edit</Button>{" "}
                      <Button variant="danger" onClick={() => confirm(`Delete ${p.name}? Past bills are kept.`) && run(() => send("DELETE", `/products/${p.id}`))}>Delete</Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
