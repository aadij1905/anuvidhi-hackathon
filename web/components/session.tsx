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
    <div className="px-5 pb-4 text-xs text-brand-light/80">
      <div className="font-semibold text-white">{s.name}</div>
      <div>{[s.sub_type, s.scheme === "COMPOSITION" ? "Composition" : null].filter(Boolean).join(" · ")}</div>
      <button onClick={() => { setSession(null); router.replace("/login"); }} className="mt-2 underline hover:text-white">Log out</button>
    </div>
  );
}
