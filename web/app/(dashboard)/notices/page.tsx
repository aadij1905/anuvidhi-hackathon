"use client";
import { useState } from "react";
import { post } from "@/lib/api";
import { Button, Card } from "@/components/ui";

const EXAMPLES = [
  "Intimation in DRC-01C: ITC availed in GSTR-3B exceeds ITC available in GSTR-2B for the period. Pay the difference or explain within 7 days.",
  "Your vehicle was intercepted and goods detained as no valid e-way bill was found. Show cause why penalty should not be levied.",
  "Notice for late filing of GSTR-3B and interest on delayed payment of tax.",
];

export default function Notices() {
  const [text, setText] = useState(EXAMPLES[0]);
  const [txnDate, setTxnDate] = useState("");
  const [res, setRes] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const go = async () => {
    setBusy(true);
    try { setRes(await post("/notices/explain", { text, txn_date: txnDate || null })); } finally { setBusy(false); }
  };
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-brand-dark">Notice explainer</h1>
      <Card>
        <textarea value={text} onChange={(e) => setText(e.target.value)} rows={5} className="w-full rounded-lg border p-2 text-sm" data-testid="notice-text" />
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <label className="text-sm">Transaction date <input type="date" value={txnDate} onChange={(e) => setTxnDate(e.target.value)} className="rounded border px-2 py-1" /></label>
          <Button onClick={go} disabled={busy} data-testid="explain">Explain</Button>
          {EXAMPLES.map((e, i) => <button key={i} onClick={() => setText(e)} className="text-xs text-brand underline">example {i + 1}</button>)}
        </div>
        <p className="mt-2 text-xs text-stone-500">Answers come only from a small dated knowledge base (CGST Act s.16, 37, 39, 47, 50, 68, 129; Rules 36, 59, 88D, 138), filtered to the rules in force on the transaction date. Weak matches return “Check with your CA”.</p>
      </Card>
      {res && (
        <Card title={res.fallback ? "Check with your CA" : "Explanation"}>
          <div className="whitespace-pre-wrap text-sm" data-testid="notice-answer">{res.answer}</div>
          {res.citations.length > 0 && (
            <ul className="mt-3 space-y-1 text-xs text-stone-600">{res.citations.map((c: any) => (
              <li key={c.section}>📚 {c.source} <b>{c.section}</b> · in force from {c.effective_from}{c.effective_to ? ` to ${c.effective_to}` : ""} · score {c.score}</li>))}</ul>)}
        </Card>)}
    </div>
  );
}
