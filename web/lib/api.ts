export const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

/** Logged-in business, kept in this browser (demo login: store name + password). */
export type Session = { id: number; name: string; phone: string; gstin: string; state_code: string;
  business_type?: string | null; sub_type?: string | null; scheme?: string };
const KEY = "anuviddhi.session";
export const getSession = (): Session | null => {
  try { return JSON.parse(localStorage.getItem(KEY) || "null"); } catch { return null; }
};
export const setSession = (s: Session | null) => {
  try { if (s) localStorage.setItem(KEY, JSON.stringify(s)); else localStorage.removeItem(KEY); } catch { /* private mode */ }
};
export const bizId = () => getSession()?.id ?? 1;

export async function get<T = any>(path: string): Promise<T> {
  const r = await fetch(API + path, { cache: "no-store" });
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json();
}

export async function post<T = any>(path: string, body?: unknown): Promise<T> {
  const r = await fetch(API + path, {
    method: "POST",
    headers: body instanceof FormData ? undefined : { "Content-Type": "application/json" },
    body: body instanceof FormData ? body : JSON.stringify(body ?? {}),
  });
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json();
}

export const mediaUrl = (uri: string) => `${API}/media/${uri}`;

/** Indian digit grouping: 123456 -> 1,23,456 */
export const inr = (x: number | null | undefined, paise = false) =>
  x == null ? "—" : "₹" + Number(x).toLocaleString("en-IN", { minimumFractionDigits: paise ? 2 : 0, maximumFractionDigits: paise ? 2 : 0 });

export const decide = (id: number, decision: "APPROVE" | "REJECT", choice?: string) =>
  post(`/approvals/${id}/decide`, { decision, choice, decided_by: "ca:portal" });
