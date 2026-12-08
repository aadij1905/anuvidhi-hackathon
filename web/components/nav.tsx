"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { getSession } from "@/lib/api";

// 24x24 stroke icons (Lucide-style paths), so the nav needs no icon library.
const ICON: Record<string, string> = {
  chat: "M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z",
  box: "M21 8 12 3 3 8v8l9 5 9-5zM3 8l9 5 9-5M12 13v8",
  grid: "M3 3h7v9H3zM14 3h7v5h-7zM14 12h7v9h-7zM3 16h7v5H3z",
  check: "M9 11l3 3L22 4M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11",
  repeat: "M17 1l4 4-4 4M3 11V9a4 4 0 0 1 4-4h14M7 23l-4-4 4-4M21 13v2a4 4 0 0 1-4 4H3",
  file: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M8 13h8M8 17h8",
  truck: "M1 3h15v13H1zM16 8h4l3 3v5h-7zM5.5 21a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM18.5 21a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z",
  book: "M4 19.5A2.5 2.5 0 0 1 6.5 17H20V2H6.5A2.5 2.5 0 0 0 4 4.5zM4 19.5A2.5 2.5 0 0 0 6.5 22H20v-5",
  gauge: "M12 14l4-4M3.3 19a10 10 0 1 1 17.4 0",
  users: "M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM23 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75",
};

export function Icon({ name, className = "h-4 w-4" }: { name: string; className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden>
      <path d={ICON[name]} />
    </svg>
  );
}

const GROUPS: [string, [string, string, string][]][] = [
  ["Business", [["/dashboard", "Overview", "grid"], ["/simulator", "WhatsApp", "chat"], ["/products", "Products & stock", "box"]]],
  ["Compliance", [["/approvals", "Approvals", "check"], ["/reconciliation", "ITC reconciliation", "repeat"],
    ["/returns", "Returns", "file"], ["/eway", "E-way bills", "truck"], ["/notices", "Notices", "book"]]],
  ["Quality", [["/eval", "Evaluation", "gauge"]]],
];

export function Nav() {
  const path = usePathname();
  const [isCa, setIsCa] = useState(false);
  useEffect(() => setIsCa(!!getSession()?.ca), [path]);
  const groups = isCa ? [["CA practice", [["/clients", "Clients", "users"]]] as (typeof GROUPS)[number], ...GROUPS] : GROUPS;
  return (
    <nav className="flex gap-1 overflow-x-auto px-3 pb-3 md:flex-col md:gap-0 md:overflow-visible">
      {groups.map(([group, items]) => (
        <div key={group} className="contents md:block md:pb-4">
          <div className="hidden px-3 pb-1 text-[11px] font-semibold uppercase tracking-wider text-stone-400 md:block">{group}</div>
          {items.map(([href, label, icon]) => {
            const on = path === href || path.startsWith(href + "/");
            return (
              <Link key={href} href={href} aria-current={on ? "page" : undefined}
                className={`flex items-center gap-2.5 whitespace-nowrap rounded-md px-3 py-2 text-sm transition ${
                  on ? "bg-brand-light font-medium text-brand-dark" : "text-stone-600 hover:bg-stone-100 hover:text-stone-900"}`}>
                <Icon name={icon} className={`h-4 w-4 ${on ? "text-brand" : "text-stone-400"}`} />
                {label}
              </Link>
            );
          })}
        </div>
      ))}
    </nav>
  );
}

export function Logo() {
  return (
    <div className="flex items-center gap-2.5">
      <span className="grid h-8 w-8 place-items-center rounded-lg bg-brand text-white">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" className="h-[18px] w-[18px]" aria-hidden>
          <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" /><path d="M9 12l2 2 4-4" />
        </svg>
      </span>
      <div className="leading-tight">
        <div className="font-semibold tracking-tight text-stone-900">Anuviddhi</div>
        <div className="text-[11px] text-stone-500">GST on WhatsApp</div>
      </div>
    </div>
  );
}
