"use client";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { get, getSession, Session, setSession } from "@/lib/api";

/** Sidebar footer: who is logged in, log out, and send visitors without a session to /login. */
export function SessionBox() {
  const router = useRouter();
  const path = usePathname();
  const [s, setS] = useState<Session | null>(null);

  useEffect(() => {
    const cur = getSession();
    setS(cur);
    if (!cur && path !== "/login") router.replace("/login");
    if (cur) // the business may be gone after "Reset demo data"
      get<Session[]>("/businesses").then((all) => {
        if (!all.some((b) => b.id === cur.id)) { setSession(null); router.replace("/login"); }
      }).catch(() => {});
  }, [path, router]);

  if (!s) return null;
  return (
    <div className="hidden items-center gap-3 border-t border-stone-200 px-5 py-4 md:flex">
      <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-stone-100 text-xs font-semibold text-stone-600">
        {s.name.split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase()}
      </span>
      <div className="min-w-0 text-xs">
        <div className="truncate font-medium text-stone-900" title={s.name}>{s.name}</div>
        <div className="truncate text-stone-500">{s.ca ? `CA view · ${s.ca.name}` : [s.sub_type, s.scheme === "COMPOSITION" ? "Composition"
          : s.scheme === "UNREGISTERED" ? "Not GST-registered" : null].filter(Boolean).join(" · ")}</div>
        <button onClick={() => { setSession(null); router.replace("/login"); }} className="mt-0.5 text-stone-500 hover:text-brand">Log out</button>
      </div>
    </div>
  );
}
