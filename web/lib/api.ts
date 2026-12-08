export const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

/** Logged-in business, kept in this browser. A CA session also carries `ca` and can switch between its clients. */
export type Session = { id: number; name: string; phone: string; gstin: string; state_code: string;
  business_type?: string | null; sub_type?: string | null; scheme?: string; token: string;
  ca?: { id: number; name: string; email: string } };
const KEY = "anuviddhi.session";
export const getSession = (): Session | null => {
  try { return JSON.parse(localStorage.getItem(KEY) || "null"); } catch { return null; }
};
export const setSession = (s: Session | null) => {
  try { if (s) localStorage.setItem(KEY, JSON.stringify(s)); else localStorage.removeItem(KEY); } catch { /* private mode */ }
};
export const bizId = () => getSession()?.id ?? 1;
const auth = (): Record<string, string> => {
  const t = getSession()?.token;
  return t ? { Authorization: `Bearer ${t}` } : {};
};

/** Every call carries the login token; a missing or expired login sends the user back to /login. */
export async function call<T = any>(method: string, path: string, body?: unknown): Promise<T> {
  const form = body instanceof FormData;
  const r = await fetch(API + path, {
    method, cache: "no-store",
    headers: { ...auth(), ...(body === undefined || form ? {} : { "Content-Type": "application/json" }) },
    body: body === undefined ? undefined : form ? (body as FormData) : JSON.stringify(body),
  });
  if (r.status === 401 && !path.startsWith("/auth/") && typeof window !== "undefined") {
    setSession(null);
    window.location.href = "/login";
  }
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json();
}
export const get = <T = any>(path: string) => call<T>("GET", path);
export const post = <T = any>(path: string, body?: unknown) => call<T>("POST", path, body ?? {});

export const mediaUrl = (uri: string) => `${API}/media/${uri}?t=${encodeURIComponent(getSession()?.token ?? "")}`;

/** Indian digit grouping: 123456 -> 1,23,456 */
export const inr = (x: number | null | undefined, paise = false) =>
  x == null ? "—" : "₹" + Number(x).toLocaleString("en-IN", { minimumFractionDigits: paise ? 2 : 0, maximumFractionDigits: paise ? 2 : 0 });

/** Who decided is taken from the login on the server. */
export const decide = (id: number, decision: "APPROVE" | "REJECT", choice?: string) =>
  post(`/approvals/${id}/decide`, { decision, choice });
