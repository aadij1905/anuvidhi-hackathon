import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";
import { SessionBox } from "@/components/session";

export const metadata: Metadata = { title: "Anuviddhi", description: "WhatsApp-first GST compliance assistant" };

const NAV = [
  ["/simulator", "💬 WhatsApp simulator"],
  ["/products", "📦 Products & stock"],
  ["/dashboard", "📊 Dashboard"],
  ["/approvals", "✅ Approvals"],
  ["/reconciliation", "🔁 Reconciliation"],
  ["/returns", "📑 Returns"],
  ["/eway", "🚚 E-way bills"],
  ["/notices", "📚 Notices"],
  ["/eval", "🧪 Evaluation"],
];

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <div className="flex min-h-screen flex-col md:flex-row">
          <aside className="bg-brand-dark text-white md:w-60 md:shrink-0 print:hidden">
            <div className="px-5 py-4">
              <div className="text-xl font-bold tracking-tight">Anuviddhi</div>
              <div className="text-xs text-brand-light/80">GST on WhatsApp · CA portal</div>
            </div>
            <nav className="flex gap-1 overflow-x-auto px-2 pb-3 md:flex-col md:overflow-visible">
              {NAV.map(([href, label]) => (
                <Link key={href} href={href} className="whitespace-nowrap rounded-lg px-3 py-2 text-sm text-brand-light hover:bg-brand">
                  {label}
                </Link>
              ))}
            </nav>
            <SessionBox />
          </aside>
          <main className="min-w-0 flex-1 p-4 md:p-6 print:p-0">{children}</main>
        </div>
      </body>
    </html>
  );
}
