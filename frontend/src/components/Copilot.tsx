import { providerLabel } from "./LlmSettings";
import { useRef, useState } from "react";
import { api } from "../lib/api";

const providerName = (m: string) =>
  m === "offline" ? "offline reasoner" : providerLabel(m);

interface Msg {
  role: "user" | "ai";
  text: string;
  meta?: string;
  banner?: string | null;
}

const SUGGESTIONS = [
  "Is the packer sealing correctly?",
  "Are we within the pressure envelope?",
  "Why is the tubing buckling?",
  "What should I do next?",
];

export function Copilot({ mode }: { mode: string }) {
  const [msgs, setMsgs] = useState<Msg[]>([
    { role: "ai", text: "AI Copilot online. Ask me about the tool state, integrity, envelope limits, or the next operational step." },
  ]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const chatRef = useRef<HTMLDivElement>(null);

  const ask = async (question: string) => {
    if (!question.trim() || busy) return;
    setMsgs((m) => [...m, { role: "user", text: question }]);
    setQ("");
    setBusy(true);
    try {
      const r = await api.copilot(question);
      setMsgs((m) => [...m, {
        role: "ai",
        text: r.answer,
        banner: r.safety_banner,
        meta: `${r.mode}${r.tools_used.length ? " · tools: " + r.tools_used.join(", ") : ""}${r.note ? " · " + r.note : ""}`,
      }]);
    } catch {
      setMsgs((m) => [...m, { role: "ai", text: "Copilot request failed." }]);
    } finally {
      setBusy(false);
      setTimeout(() => chatRef.current?.scrollTo(0, 1e6), 50);
    }
  };

  return (
    <div className="panel" style={{ flex: 1, minHeight: 0 }}>
      <div className="head">
        <span>AI Copilot</span>
        <span className="pill" style={{ padding: "2px 8px" }}>
          <span className="dot ai" /> {providerName(mode)}
        </span>
      </div>
      <div className="body copilot">
        <div className="chat" ref={chatRef}>
          {msgs.map((m, i) => (
            <div key={i} className={`msg ${m.role}`}>
              {m.banner && <div className="banner-crit">⚠ {m.banner}</div>}
              {m.role === "ai" ? (
                <div className="md" style={{ whiteSpace: "pre-wrap" }}>{m.text}</div>
              ) : (
                m.text
              )}
              {m.meta && <div className="meta">{m.meta}</div>}
            </div>
          ))}
          {busy && <div className="msg ai"><span className="spin">◐</span> reasoning…</div>}
        </div>
        <div className="suggest">
          {SUGGESTIONS.map((s) => (
            <button key={s} onClick={() => ask(s)}>{s}</button>
          ))}
        </div>
        <div className="chat-input">
          <input value={q} placeholder="Ask the copilot…"
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && ask(q)} />
          <button className="cmd primary" onClick={() => ask(q)} disabled={busy}>Send</button>
        </div>
      </div>
    </div>
  );
}
