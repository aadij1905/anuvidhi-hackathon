"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { post, Session, setSession } from "@/lib/api";
import { Button, Card } from "@/components/ui";

const TYPES: { id: string; label: string; icon: string; subs: string[] }[] = [
  { id: "RETAIL", label: "Retail shop", icon: "🏪", subs: ["Electronics", "Hardware & building materials", "General store / Kirana",
    "Pharmacy / Medical", "Clothing & textiles", "Mobile & accessories", "Furniture", "Cosmetics & beauty",
    "Stationery & books", "Auto parts", "Jewellery"] },
  { id: "WHOLESALE", label: "Wholesaler / Distributor", icon: "🚚", subs: ["FMCG", "Electronics", "Building materials", "Pharma", "Textiles"] },
  { id: "MANUFACTURER", label: "Manufacturer", icon: "🏭", subs: ["Food processing", "Textiles & garments", "Furniture", "Plastics",
    "Metal & engineering"] },
  { id: "FOOD", label: "Restaurant / Food", icon: "🍽️", subs: ["Restaurant", "Cafe", "Sweet shop", "Cloud kitchen", "Caterer"] },
  { id: "SERVICES", label: "Service provider", icon: "🛠️", subs: ["Salon & spa", "Repair & maintenance", "Clinic / Diagnostics",
    "Coaching / Education", "Transport & logistics", "IT & consulting", "Contractor"] },
  { id: "OTHER", label: "Something else", icon: "✨", subs: [] },
];
const UNITS = ["NOS", "PCS", "BAG", "KGS", "LTR", "MTR", "BOX", "SET"];
type Prod = { name: string; hsn: string; unit: string; price: string; stock: string; low_stock: string };
const blank: Prod = { name: "", hsn: "", unit: "NOS", price: "", stock: "", low_stock: "" };

const input = "w-full rounded-lg border border-stone-300 px-3 py-2 text-sm focus:border-brand focus:outline-none";
const label = "mb-1 block text-xs font-medium text-stone-600";

export default function Login() {
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [f, setF] = useState({ name: "", password: "", phone: "+91", gstin: "", type: "", sub: "", subOther: "",
    scheme: "REGULAR", turnover: "", address: "", special: false });
  const [prods, setProds] = useState<Prod[]>([]);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const type = TYPES.find((t) => t.id === f.type);

  const done = (b: Session) => { setSession(b); router.replace("/simulator"); };
  const fail = (e: unknown) => {
    const m = String(e).match(/"detail":\s*"([^"]+)"/);
    setError(m ? m[1] : String(e).includes("422") ? "Please check the highlighted details." : String(e));
  };

  const login = async () => {
    setBusy(true); setError(null);
    try { done(await post<Session>("/auth/login", { name: f.name, password: f.password })); } catch (e) { fail(e); } finally { setBusy(false); }
  };
  const signup = async () => {
    if (!f.type) return setError("Pick what kind of business you run.");
    setBusy(true); setError(null);
    try {
      done(await post<Session>("/auth/signup", {
        name: f.name, password: f.password, phone: f.phone.replace(/\s/g, ""), gstin: f.gstin.trim().toUpperCase(),
        business_type: f.type, sub_type: (f.sub === "Other" ? f.subOther : f.sub) || null, scheme: f.scheme,
        annual_turnover: f.turnover ? Number(f.turnover) : null, address: f.address.trim() || null,
        special_category_state: f.scheme === "COMPOSITION" && f.special,
        products: prods.filter((p) => p.name.trim()).map((p) => ({ name: p.name.trim(), hsn: p.hsn.trim() || null, unit: p.unit,
          price: p.price ? Number(p.price) : null, stock: Number(p.stock || 0), low_stock: Number(p.low_stock || 0) })),
      }));
    } catch (e) { fail(e); } finally { setBusy(false); }
  };

  return (
    <div className="mx-auto max-w-3xl">
      <h1 className="text-2xl font-bold text-brand-dark">Welcome to Anuviddhi</h1>
      <p className="mb-4 text-sm text-stone-600">GST on WhatsApp for every Indian business. Each business keeps its own customers, bills and stock.</p>
      <div className="mb-4 inline-flex rounded-lg border border-stone-300 bg-white p-1">
        {(["login", "signup"] as const).map((m) => (
          <button key={m} onClick={() => { setMode(m); setError(null); }}
            className={`rounded-md px-4 py-1.5 text-sm font-medium ${mode === m ? "bg-brand text-white" : "text-stone-600"}`}>
            {m === "login" ? "Log in" : "Create account"}
          </button>
        ))}
      </div>
      {error && <div className="mb-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</div>}

      {mode === "login" ? (
        <Card title="Log in">
          <form onSubmit={(e) => { e.preventDefault(); login(); }} className="grid gap-3 sm:max-w-sm">
            <div><label className={label} htmlFor="ln">Store / business name</label><input id="ln" className={input} value={f.name} onChange={set("name")} autoComplete="username" required /></div>
            <div><label className={label} htmlFor="lp">Password</label><input id="lp" type="password" className={input} value={f.password} onChange={set("password")} autoComplete="current-password" required /></div>
            <Button type="submit" disabled={busy}>{busy ? "Logging in…" : "Log in"}</Button>
            <p className="text-xs text-stone-500">Demo business: <b>Gupta Hardware &amp; Cement</b> / <b>gupta123</b></p>
          </form>
        </Card>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); signup(); }} className="grid gap-4">
          <Card title="1 · Your account">
            <div className="grid gap-3 sm:grid-cols-3">
              <div><label className={label} htmlFor="sn">Business name</label><input id="sn" className={input} value={f.name} onChange={set("name")} required minLength={2} /></div>
              <div><label className={label} htmlFor="sp">Password (6+ characters)</label><input id="sp" type="password" className={input} value={f.password} onChange={set("password")} required minLength={6} autoComplete="new-password" /></div>
              <div><label className={label} htmlFor="sw">Your WhatsApp number</label><input id="sw" className={input} value={f.phone} onChange={set("phone")} required pattern="\+\d{10,15}" title="With country code, e.g. +919812345678" /></div>
            </div>
            <p className="mt-2 text-xs text-stone-500">Everyone messages one common Anuviddhi number; we know it&apos;s you from this WhatsApp number.</p>
          </Card>

          <Card title="2 · What kind of business?">
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {TYPES.map((t) => (
                <button type="button" key={t.id} onClick={() => setF({ ...f, type: t.id, sub: "" })}
                  className={`rounded-xl border p-3 text-left text-sm ${f.type === t.id ? "border-brand bg-brand-light" : "border-stone-200 bg-white hover:border-brand"}`}>
                  <div className="text-xl">{t.icon}</div><div className="font-medium">{t.label}</div>
                </button>
              ))}
            </div>
            {type && (
              <div className="mt-3 flex flex-wrap gap-2">
                {[...type.subs, "Other"].map((s) => (
                  <button type="button" key={s} onClick={() => setF({ ...f, sub: s })}
                    className={`rounded-full border px-3 py-1 text-xs ${f.sub === s ? "border-brand bg-brand text-white" : "border-stone-300 bg-white"}`}>{s}</button>
                ))}
              </div>
            )}
            {(f.sub === "Other" || f.type === "OTHER") && (
              <input className={`${input} mt-2 sm:max-w-sm`} placeholder="Tell us what you do" value={f.subOther} onChange={set("subOther")} />
            )}
          </Card>

          <Card title="3 · GST details">
            <div className="grid gap-3 sm:grid-cols-3">
              <div><label className={label} htmlFor="sg">GSTIN</label><input id="sg" className={`${input} uppercase`} value={f.gstin} onChange={set("gstin")} required minLength={15} maxLength={15} />
                <p className="mt-1 text-xs text-stone-500">Your state comes from its first 2 digits{f.gstin.length >= 2 ? ` (${f.gstin.slice(0, 2)})` : ""}.</p></div>
              <div><span className={label}>GST scheme</span>
                <div className="flex gap-2">
                  {[["REGULAR", "Regular"], ["COMPOSITION", "Composition"]].map(([v, l]) => (
                    <button type="button" key={v} onClick={() => setF({ ...f, scheme: v })}
                      className={`flex-1 rounded-lg border px-3 py-2 text-sm ${f.scheme === v ? "border-brand bg-brand-light font-medium" : "border-stone-300 bg-white"}`}>{l}</button>
                  ))}
                </div></div>
              <div><label className={label} htmlFor="st">Last year&apos;s turnover (₹, approx.)</label><input id="st" type="number" min={0} className={input} value={f.turnover} onChange={set("turnover")} placeholder="e.g. 4000000" /></div>
            </div>
            <div className="mt-3"><label className={label} htmlFor="sa">Business address (printed on every invoice, rule 46)</label>
              <input id="sa" className={input} value={f.address} onChange={set("address")} placeholder="Shop no., street, city, PIN" /></div>
            {f.scheme === "COMPOSITION" && (
              <label className="mt-3 flex items-start gap-2 text-sm">
                <input type="checkbox" className="mt-1" checked={f.special} onChange={(e) => setF({ ...f, special: e.target.checked })} />
                <span>My business is registered in Arunachal Pradesh, Manipur, Meghalaya, Mizoram, Nagaland, Sikkim, Tripura or Uttarakhand
                  <span className="block text-xs text-stone-500">The composition limit is lower there (notification 14/2019-Central Tax).</span></span>
              </label>
            )}
          </Card>

          <Card title="4 · Products and opening stock (optional)" right={<Button type="button" variant="outline" onClick={() => setProds([...prods, { ...blank }])}>+ Add product</Button>}>
            {prods.length === 0 ? <p className="text-sm text-stone-500">Add what you sell so the bot knows its HSN code and keeps stock. You can do this later too.</p> : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[640px] text-sm">
                  <thead className="text-left text-xs uppercase text-stone-500"><tr><th>Name</th><th>HSN</th><th>Unit</th><th>Price ₹</th><th>Stock</th><th>Alert at</th><th /></tr></thead>
                  <tbody>{prods.map((p, i) => {
                    const upd = (k: keyof Prod) => (e: { target: { value: string } }) => setProds(prods.map((x, j) => j === i ? { ...x, [k]: e.target.value } : x));
                    return (
                      <tr key={i}>
                        <td className="pr-1 py-1"><input aria-label="Product name" className={input} value={p.name} onChange={upd("name")} /></td>
                        <td className="pr-1"><input aria-label="HSN" className={input} value={p.hsn} onChange={upd("hsn")} pattern="\d{4,8}" title="4 to 8 digits" /></td>
                        <td className="w-24 pr-1"><select aria-label="Unit" className={input} value={p.unit} onChange={upd("unit")}>{UNITS.map((u) => <option key={u}>{u}</option>)}</select></td>
                        <td className="pr-1"><input aria-label="Price" type="number" min={0} className={input} value={p.price} onChange={upd("price")} /></td>
                        <td className="pr-1"><input aria-label="Opening stock" type="number" min={0} className={input} value={p.stock} onChange={upd("stock")} /></td>
                        <td className="pr-1"><input aria-label="Low stock alert" type="number" min={0} className={input} value={p.low_stock} onChange={upd("low_stock")} /></td>
                        <td><button type="button" aria-label="Remove" onClick={() => setProds(prods.filter((_, j) => j !== i))} className="px-2 text-stone-400 hover:text-red-600">✕</button></td>
                      </tr>
                    );
                  })}</tbody>
                </table>
              </div>
            )}
          </Card>
          <Button type="submit" disabled={busy} className="sm:w-60">{busy ? "Creating…" : "Create account"}</Button>
        </form>
      )}
    </div>
  );
}
