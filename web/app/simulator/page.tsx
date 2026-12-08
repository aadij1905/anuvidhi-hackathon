"use client";
import { useEffect, useRef, useState } from "react";
import { API, bizId, get, getSession, mediaUrl, post, setSession } from "@/lib/api";

type Msg = {
  id: number; direction: "IN" | "OUT"; channel: string; to_phone: string | null; body: string | null;
  media_uri: string | null; buttons: { id: string; title: string }[] | null; meta: any; created_at: string;
};
type Sample = { label: string; media_uri: string; type: string; filename: string; group: string };

function Bubble({ m, owner, onTap, used }: { m: Msg; owner: string; onTap: (id: string, title: string) => void; used: Set<string> }) {
  const isSystem = m.direction === "IN" && (m.channel === "PORTAL" || m.channel === "SYSTEM");
  if (isSystem) {
    return <div className="my-2 text-center"><span className="rounded-md bg-amber-50 px-2 py-1 text-[11px] text-amber-800">⚙️ {m.body}</span></div>;
  }
  const toSupplier = m.direction === "OUT" && (m.meta?.kind === "supplier_nudge" || m.meta?.kind === "stranger_ack");
  const mine = m.direction === "IN";
  const kind = m.meta?.type;
  return (
    <div className={`my-1.5 flex ${mine ? "justify-end" : "justify-start"}`} data-testid={mine ? "msg-in" : toSupplier ? "msg-supplier" : "msg-out"}>
      <div className={`max-w-[85%] rounded-lg px-3 py-2 text-sm shadow-sm ${mine ? "bg-[#d9fdd3]" : toSupplier ? "border border-dashed border-brand-accent bg-orange-50" : "bg-white"}`}>
        {toSupplier && <div className="mb-1 text-[11px] font-semibold text-brand-accent">📤 Sent to supplier · {m.meta?.party} ({m.to_phone})</div>}
        {m.media_uri && (kind === "audio" || /\.(wav|ogg|webm|mp3|m4a)$/.test(m.media_uri) ? (
          <audio controls src={mediaUrl(m.media_uri)} className="mb-1 h-9 w-56" />
        ) : /\.pdf$/.test(m.media_uri) ? (
          <a href={mediaUrl(m.media_uri)} target="_blank" className="mb-1 block text-brand underline">📄 {m.meta?.filename ?? "document.pdf"}</a>
        ) : (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={mediaUrl(m.media_uri)} alt="bill" className="mb-1 max-h-56 rounded" />
        ))}
        {m.body && <div className="whitespace-pre-wrap break-words">{m.body.replace(/\*(.+?)\*/g, "$1")}</div>}
        {m.meta?.delivery_error && <div className="mt-1 text-[11px] text-red-600">⚠️ WhatsApp delivery failed: {String(m.meta.delivery_error).slice(0, 160)}</div>}
        <div className="mt-1 text-right text-[10px] text-stone-400">{new Date(m.created_at + "Z").toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</div>
        {m.buttons && m.buttons.length > 0 && (
          <div className="mt-2 flex flex-col gap-1 border-t border-stone-100 pt-2">
            {m.buttons.map((b) => (
              <button key={b.id} disabled={used.has(m.id + ":")} onClick={() => onTap(b.id, b.title)}
                className="rounded-md py-1.5 text-center text-sm font-medium text-sky-700 hover:bg-sky-50 disabled:text-stone-400">
                {b.title}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export default function Simulator() {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [samples, setSamples] = useState<Sample[]>([]);
  const [text, setText] = useState("");
  const [waiting, setWaiting] = useState(false);
  const [recording, setRecording] = useState<MediaRecorder | null>(null);
  const [owner, setOwner] = useState("+919876500001");
  const [isDemo, setIsDemo] = useState(true); // the seeded demo business owns the sample bills and voice notes
  const [error, setError] = useState<string | null>(null);
  const [used] = useState(() => new Set<string>());
  const since = useRef(0);
  const scroller = useRef<HTMLDivElement>(null);

  useEffect(() => {
    get<Sample[]>("/simulator/samples").then(setSamples).catch((e) => setError(String(e)));
    const me = getSession();
    if (me) setOwner(me.phone);
    setIsDemo(bizId() === 1);
    const poll = async () => {
      try {
        const rows = await get<Msg[]>(`/simulator/outbound?since=${since.current}&business_id=${bizId()}`);
        if (rows.length) {
          const restarted = rows[0].id <= since.current; // backend was reset
          since.current = rows[rows.length - 1].id;
          setMsgs((m) => (restarted ? rows : [...m, ...rows]));
          if (rows.some((r) => r.direction === "OUT")) setWaiting(false);
        }
        setError(null);
      } catch (e) {
        setError(String(e));
      }
    };
    poll();
    const t = setInterval(poll, 900);
    return () => clearInterval(t);
  }, []);

  useEffect(() => { scroller.current?.scrollTo({ top: 1e9, behavior: "smooth" }); }, [msgs, waiting]);

  const send = async (payload: Record<string, unknown>) => {
    setWaiting(true);
    await post("/simulator/inbound", { ...payload, business_id: bizId() }).catch((e) => { setError(String(e)); setWaiting(false); });
  };
  const sendText = () => { if (text.trim()) { send({ type: "text", text: text.trim() }); setText(""); } };
  const upload = async (file: Blob, name: string) => {
    const fd = new FormData();
    fd.append("file", file, name);
    const up = await post<{ media_uri: string; type: string; filename: string }>("/simulator/upload", fd);
    send({ type: up.type, media_uri: up.media_uri, filename: up.filename });
  };
  const toggleMic = async () => {
    if (recording) { recording.stop(); setRecording(null); return; }
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const rec = new MediaRecorder(stream);
    const chunks: Blob[] = [];
    rec.ondataavailable = (e) => chunks.push(e.data);
    rec.onstop = () => { stream.getTracks().forEach((t) => t.stop()); upload(new Blob(chunks, { type: rec.mimeType }), "voice.webm"); };
    rec.start();
    setRecording(rec);
  };
  const reset = async () => {
    if (!confirm("Reset demo data? This also removes any accounts created since the last reset.")) return;
    await post("/demo/reset");
    if (bizId() !== 1) { setSession(null); window.location.href = "/login"; return; }
    since.current = 0;
    setMsgs([]);
    used.clear();
  };

  const groups: [string, string][] = [["voice", "Voice notes"], ["demo", "Demo bills (planted errors)"], ["ledger", "Other bills"]];
  return (
    <div className="flex flex-col gap-4 lg:flex-row">
      <div className="mx-auto flex h-[calc(100vh-3rem)] w-full max-w-md flex-col overflow-hidden rounded-2xl border border-stone-300 bg-[#efeae2] shadow-lg">
        <div className="flex items-center gap-3 bg-brand-dark px-4 py-3 text-white">
          <div className="flex h-9 w-9 items-center justify-center rounded-full bg-brand-accent font-bold">A</div>
          <div>
            <div className="font-semibold">Anuviddhi</div>
            <div className="text-xs text-brand-light/80">{waiting ? "typing…" : "GST assistant · online"}</div>
          </div>
        </div>
        <div ref={scroller} className="flex-1 overflow-y-auto px-3 py-2" data-testid="chat">
          {msgs.length === 0 && (
            <div className="mt-10 rounded-lg bg-white/80 p-4 text-center text-sm text-stone-600">
              Send a bill photo, PDF, voice note or a message.{isDemo ? " Try the samples on the right →" : ""}
            </div>
          )}
          {msgs.map((m) => (
            <Bubble key={m.id} m={m} owner={owner} used={used}
              onTap={(id, title) => { used.add(m.id + ":"); send({ type: "button", button_id: id, button_title: title }); }} />
          ))}
          {waiting && <div className="my-1 w-16 rounded-lg bg-white px-3 py-2 text-center text-stone-400 shadow-sm">•••</div>}
        </div>
        <div className="flex items-center gap-2 bg-stone-100 px-2 py-2">
          <label className="cursor-pointer rounded-full p-2 text-xl hover:bg-stone-200" title="Attach photo / PDF / audio">
            📎<input type="file" className="hidden" accept="image/*,application/pdf,audio/*" data-testid="attach"
              onChange={(e) => e.target.files?.[0] && upload(e.target.files[0], e.target.files[0].name)} />
          </label>
          <input value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === "Enter" && sendText()}
            placeholder="Type a message" className="flex-1 rounded-full border-0 px-4 py-2 text-sm outline-none" data-testid="composer" />
          {text ? (
            <button onClick={sendText} className="rounded-full bg-brand p-2 px-3 text-white" data-testid="send">➤</button>
          ) : (
            <button onClick={toggleMic} className={`rounded-full p-2 px-3 text-white ${recording ? "animate-pulse bg-red-600" : "bg-brand"}`} title="Record voice note">🎤</button>
          )}
        </div>
      </div>

      <div className="w-full space-y-4 lg:w-96">
        {error && <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">Backend not reachable at {API}. Run <code>make up</code> then <code>make seed</code>.</div>}
        <div className="rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
          <div className="mb-2 flex items-center justify-between">
            <h2 className="font-semibold text-brand-dark">Demo controls</h2>
            <button onClick={reset} className="text-xs text-brand-accent underline" data-testid="reset">Reset demo data</button>
          </div>
          <div className="flex flex-wrap gap-2">
            <button onClick={() => send({ type: "button", button_id: "cmd:digest", button_title: "IMS digest" })}
              className="rounded-full bg-brand-light px-3 py-1 text-sm text-brand-dark" data-testid="digest">📊 Weekly IMS digest</button>
            <button onClick={() => send({ type: "text", text: "tax summary" })} className="rounded-full bg-brand-light px-3 py-1 text-sm text-brand-dark">📈 Tax summary</button>
          </div>
        </div>
        {!isDemo && (
          <div className="rounded-xl border border-stone-200 bg-white p-4 text-sm text-stone-600 shadow-sm">
            The sample bills and voice notes belong to the demo business. Send your own bill photo, PDF, voice note or a
            message like <i>&quot;Verma ji ko 4 fan bheje, 10 hazaar ka bill&quot;</i>.
          </div>
        )}
        {isDemo && groups.map(([g, title]) => (
          <div key={g} className="rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
            <h3 className="mb-2 text-sm font-semibold text-stone-700">{title}</h3>
            <div className="space-y-1">
              {samples.filter((s) => s.group === g).map((s) => (
                <button key={s.media_uri} data-testid={`sample-${s.filename}`}
                  onClick={() => send({ type: s.type, media_uri: s.media_uri, filename: s.filename })}
                  className="block w-full truncate rounded-md px-2 py-1 text-left text-sm hover:bg-brand-light" title={s.label}>
                  {s.label}
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
