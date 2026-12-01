import { useState } from "react";
import {
  ScaleIcon, UserCircleIcon, Cog6ToothIcon, Square3Stack3DIcon,
  ShieldCheckIcon, BeakerIcon,
} from "@heroicons/react/24/outline";
import { api } from "../lib/api";
import type { CouncilReply, Vote } from "../lib/types";

/**
 * AI Advisory Council — the multi-agent tab that extends YANKCO Drilling's single
 * black-box recommendation. Four role-specialised
 * agents (Drilling, Geology, Risk, Production) reason over the SAME live twin
 * in parallel, each votes GO / CAUTION / HOLD with a natural-language rationale,
 * and a safety-first Chair synthesises the consensus. Runs on the configured LLM
 * (DeepSeek/Claude/Ollama) with a deterministic offline fallback per agent.
 */
const SUGGESTIONS = [
  "Are we clear to run a pressure test?",
  "Should we keep pressuring up?",
  "Is it safe to unset the packer now?",
  "What is the single biggest risk right now?",
];

const VOTE_CLASS: Record<Vote, string> = { GO: "go", CAUTION: "caution", HOLD: "hold" };
const VOTE_ICON: Record<Vote, string> = { GO: "✓", CAUTION: "▲", HOLD: "✕" };

/** Heroicons (the Tailwind icon set) mapped to each specialist by id. */
const AGENT_ICON: Record<string, typeof Cog6ToothIcon> = {
  drilling: Cog6ToothIcon,        // mechanical set integrity
  geology: Square3Stack3DIcon,    // formation strata
  risk: ShieldCheckIcon,          // published envelope / safety
  production: BeakerIcon,         // reservoir fluids / well value
};
function AgentIcon({ id, className }: { id: string; className?: string }) {
  const I = AGENT_ICON[id] ?? Cog6ToothIcon;
  return <I className={className ?? "hi-agent"} aria-hidden="true" />;
}

/** The standing board — mirrors backend SPECIALISTS (council.py) so the idle
 * roster reads identically to the agents that later cast votes. */
const ROSTER = [
  { id: "drilling", name: "Drilling Engineer", lens: "Mechanical set integrity — J-slot release, slack-off weight, slip hold against the upward pump-up force." },
  { id: "geology", name: "Formation Geologist", lens: "Seal against the formation — differential across the element, seal capacity and remaining margin." },
  { id: "risk", name: "Risk & Safety Officer", lens: "The published envelope — MWP & tensile utilisation, active alarms. Vetoes any breach. Most conservative." },
  { id: "production", name: "Production Engineer", lens: "Well value & rig time — progress toward a valid pressure test, weighed against the cost of stalling." },
];

const PROCESS = [
  { n: "1", t: "Deliberate", d: "All four read the same live twin snapshot in parallel." },
  { n: "2", t: "Vote", d: "Each casts GO / CAUTION / HOLD with a written rationale." },
  { n: "3", t: "Consensus", d: "A safety-first Chair synthesises the call and surfaces dissent." },
];

export function AiCouncil() {
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<CouncilReply | null>(null);

  const convene = async (question?: string) => {
    if (busy) return;
    setBusy(true);
    try {
      setRes(await api.council(question));
    } catch {
      setRes(null);
    } finally {
      setBusy(false);
    }
  };

  const consensus = res?.consensus;

  return (
    <div className="advisor">
      <div className="adv-head">
        <span className="mark">AI ADVISORY COUNCIL</span>
        <span className="mono" style={{ color: "var(--accent-2)" }}>
          4 specialist agents · parallel deliberation · consensus{res ? ` · ${res.mode}` : ""}
        </span>
      </div>

      <div className="council-ask">
        <input
          value={q}
          placeholder="Ask the board a question (or convene on the live state)…"
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && convene(q.trim() || undefined)}
        />
        <button className="adv-run has-ico" onClick={() => convene(q.trim() || undefined)} disabled={busy}>
          {busy ? "Deliberating…" : <><ScaleIcon className="hi-btn" aria-hidden="true" />Convene the board</>}
        </button>
      </div>
      <div className="council-suggest">
        {SUGGESTIONS.map((s) => (
          <button key={s} className="adv-chip" onClick={() => { setQ(s); convene(s); }} disabled={busy}>
            {s}
          </button>
        ))}
      </div>

      {consensus && (
        <div className={`council-consensus ${VOTE_CLASS[consensus.verdict]}`}>
          <div className="cc-verdict">
            <span className="cc-badge">{VOTE_ICON[consensus.verdict]} {consensus.verdict}</span>
            <span className="cc-tally">
              {consensus.tally.GO} GO · {consensus.tally.CAUTION} CAUTION · {consensus.tally.HOLD} HOLD
              {consensus.dissent.length > 0 && ` · dissent: ${consensus.dissent.join(", ")}`}
            </span>
          </div>
          <div className="cc-summary"><UserCircleIcon className="hi-inline" aria-hidden="true" /> <b>Chair:</b> {consensus.summary}</div>
        </div>
      )}

      {res && (
        <div className="council-grid">
          {res.opinions.map((o) => (
            <div key={o.id} className={`council-card ${VOTE_CLASS[o.vote]}`}>
              <div className="ccard-top">
                <span className="agent"><span className="ico"><AgentIcon id={o.id} /></span>{o.name}</span>
                <span className={`vote ${VOTE_CLASS[o.vote]}`}>{VOTE_ICON[o.vote]} {o.vote}</span>
              </div>
              <div className="headline">{o.headline}</div>
              <div className="rationale">{o.rationale}</div>
              <div className="src">{o.source === "llm" ? `reasoned · ${res.mode}` : "rule-based fallback"}</div>
            </div>
          ))}
        </div>
      )}

      {!res && (
        <div className="council-idle">
          <div className="council-idle-lead">
            Four role-specialised agents assess the <b>same live twin</b> from four independent
            lenses, then reconcile into a single safety-first call — every vote and any dissent shown.
          </div>

          <div className={`council-roster${busy ? " deliberating" : ""}`}>
            {ROSTER.map((a) => (
              <div key={a.id} className="roster-card">
                <div className="roster-top">
                  <span className="ico"><AgentIcon id={a.id} /></span>
                  <span className="rname">{a.name}</span>
                </div>
                <div className="rlens">{a.lens}</div>
                <div className="rwait">
                  {busy
                    ? <><span className="spin">◐</span> deliberating…</>
                    : <>◍ standing by</>}
                </div>
              </div>
            ))}
          </div>

          {!busy && (
            <>
              <div className="council-process">
                {PROCESS.map((p) => (
                  <div key={p.n} className="proc-step">
                    <span className="proc-n">{p.n}</span>
                    <div className="proc-txt">
                      <div className="proc-t">{p.t}</div>
                      <div className="proc-d">{p.d}</div>
                    </div>
                  </div>
                ))}
              </div>

              <div className="council-legend">
                <span className="lg go">{VOTE_ICON.GO} GO — clear to proceed</span>
                <span className="lg caution">{VOTE_ICON.CAUTION} CAUTION — proceed with mitigation</span>
                <span className="lg hold">{VOTE_ICON.HOLD} HOLD — stop, a limit is at risk</span>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
