import type { Metadata } from "next";
import "./globals.css";
import { Logo, Nav } from "@/components/nav";
import { SessionBox } from "@/components/session";

export const metadata: Metadata = { title: "Anuviddhi", description: "WhatsApp-first GST compliance for micro-enterprises" };


export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <div className="flex min-h-screen flex-col md:flex-row">
          <aside className="border-b border-stone-200 bg-white md:sticky md:top-0 md:flex md:h-screen md:w-60 md:shrink-0 md:flex-col md:border-b-0 md:border-r print:hidden">
            <div className="px-5 py-4 md:py-5"><Logo /></div>
            <div className="md:flex-1 md:overflow-y-auto"><Nav /></div>
            <SessionBox />
          </aside>
          <main className="min-w-0 flex-1 p-4 md:px-8 md:py-7 print:p-0"><div className="mx-auto max-w-[1400px]">{children}</div></main>
        </div>
      </body>
    </html>
  );
}
