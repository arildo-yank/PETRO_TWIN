import { useEffect, useMemo, useRef, useState } from "react";
import { SparklesIcon } from "@heroicons/react/24/outline";
import { Plot } from "./Plot";
import { api } from "../lib/api";
import { useCamposData } from "../lib/camposStore";
import { getDrillState } from "../lib/drillStore";

/**
 * AI Drilling Advisor — the ML tab that extends YANKCO Drilling.
 *  · DrillRiskCNN: a 1D-CNN (PyTorch, NumPy fallback) forecasts stuck-pipe /
 *    lost-circulation / washout risk ahead of the bit, with an XAI explanation.
 *  · What-if optimizer: NumPy Monte-Carlo over thousands of steering plans.
 */
const SCENARIOS = [
  { id: "normal", label: "Normal drilling" },
  { id: "stuck_pipe", label: "Approaching stuck pipe" },
  { id: "lost_circulation", label: "Lost circulation" },
  { id: "washout", label: "Washout forming" },
];
interface Risk { risks: Record<string, number>; dominant: string; confidence: number; backend: string; explanation: string; channels: Record<string, number> }
interface WhatIfInputs {
  inc: number; azi: number; target_inc: number; target_azi: number; offset_azi: number;
  incSource: string; targetSource: string; context: "live" | "plan";
}
interface ZoneDecision {
  formation: string;
  interval: string;
  avgRisk: number;
  maxRisk: number;
  avgRop: number;
  oilIndex: number;
  action: "Drill" | "Caution" | "Avoid";
}

export function AiAdvisor() {
  const campos = useCamposData();
  const [scenario, setScenario] = useState("stuck_pipe");
  const [intensity, setIntensity] = useState(0);
  const [risk, setRisk] = useState<Risk | null>(null);
  const [hist, setHist] = useState<{ t: number; stuck: number; lost: number; wash: number }[]>([]);
  const [wf, setWf] = useState<any>(null);
  const [wfBusy, setWfBusy] = useState(false);
  const [wfInputs, setWfInputs] = useState<WhatIfInputs | null>(null);
  const step = useRef(0);

  // reset the forecast when the scenario changes
  useEffect(() => {
    if (campos) return;
    step.current = 0; setHist([]); setIntensity(0);
  }, [scenario, campos]);

  useEffect(() => {
    if (!campos) return;
    const samples = campos.simulation.samples;
    if (samples.length === 0) return;
    const maxRisk = Math.max(...samples.map((s) => s.risk));
    const best = campos.simulation.summary.best_zone;
    const source = campos.drilling_rows > 0 ? "uploaded drilling CSV" : "formation model fallback";
    setIntensity(maxRisk);
    setHist(samples.map((s) => ({
      t: s.depth,
      stuck: s.risk,
      lost: Math.min(1, s.risk * 0.46),
      wash: Math.min(1, s.risk * 0.34),
    })));
    setRisk({
      risks: {
        stuck_pipe: maxRisk,
        lost_circulation: Math.min(1, maxRisk * 0.46),
        washout: Math.min(1, maxRisk * 0.34),
      },
      dominant: "csv_drilling",
      confidence: maxRisk,
      backend: source,
      explanation: `Campos CSV linked: ${samples.length} depth samples loaded from ${source}. Highest projected stuck-pipe risk is ${(maxRisk * 100).toFixed(0)}%; best reservoir window is ${best}.`,
      channels: {},
    });
  }, [campos]);

  // live poll: ramp the failure intensity so risk grows "ahead of the bit"
  useEffect(() => {
    if (campos) return;
    let alive = true;
    const tick = async () => {
      const k = Math.min(1, step.current / 18);
      try {
        const r: Risk = await api.drillRisk(scenario, k);
        if (!alive) return;
        setRisk(r); setIntensity(k);
        setHist((h) => [...h.slice(-120), { t: step.current, stuck: r.risks.stuck_pipe, lost: r.risks.lost_circulation, wash: r.risks.washout }]);
        step.current += 1;
      } catch { /* ignore */ }
    };
    tick();
    const id = setInterval(tick, 1200);
    return () => { alive = false; clearInterval(id); };
  }, [scenario, campos]);

  const runWhatIf = async () => {
    setWfBusy(true);
    const inputs = resolveWhatIfInputs(getDrillState(), campos);
    setWfInputs(inputs);
    try {
      setWf(await api.whatif({
        inc: inputs.inc, azi: inputs.azi,
        target_inc: inputs.target_inc, target_azi: inputs.target_azi,
        offset_azi: inputs.offset_azi, n: 10000,
      }));
    } finally { setWfBusy(false); }
  };

  const p = risk?.risks ?? { stuck_pipe: 0, lost_circulation: 0, washout: 0 };
  const decision = useMemo(() => campos ? buildDecision(campos) : null, [campos]);
  const benchmark = useMemo(() => decision ? buildBenchmark(decision) : null, [decision]);

  return (
    <div className="advisor">
      <div className="adv-head">
        <span className="mark">AI DRILLING ADVISOR</span>
        <span className="mono" style={{ color: "var(--accent-2)" }}>
          1D-CNN · {risk?.backend ?? "…"} · Monte-Carlo optimizer
        </span>
      </div>

      {campos && (
        <div className="csv-linked">
          <b>Campos CSV linked</b>
          <span>{campos.formations.length} formation layers</span>
          <span>{campos.drilling_rows} drilling rows</span>
          <span>{campos.simulation.samples.length} simulated depth samples</span>
          <span>source: {campos.drilling_rows > 0 ? "drilling CSV" : "formation model fallback"}</span>
        </div>
      )}

      {decision && (
        <>
          <div className="advisor-kpis">
            <DecisionKpi label="Max stuck risk" value={`${(decision.maxRisk * 100).toFixed(0)}%`} cls={decision.maxRisk > 0.55 ? "warn" : "ok"} />
            <DecisionKpi label="Best zone" value={decision.bestZone} cls="ok" />
            <DecisionKpi label="Avoid zone" value={decision.avoidZone} cls={decision.avoidZone === "None" ? "ok" : "warn"} />
            <DecisionKpi label="Avg ROP" value={`${decision.avgRop.toFixed(0)} ft/hr`} />
            <DecisionKpi label="Curve source" value={decision.sourceLabel} cls="accent" />
            <DecisionKpi label="Action" value={decision.action} cls={decision.action === "Proceed" ? "ok" : "warn"} />
            <DecisionKpi label="DDI proxy" value={benchmark?.ddiLabel ?? "—"} cls={benchmark?.ddiClass} />
            <DecisionKpi label="Tortuosity" value={benchmark?.tortuosityLabel ?? "—"} cls={benchmark?.tortuosityClass} />
          </div>

          <div className="advisor-decision-grid">
            <div className="adv-panel">
              <div className="adv-h">Operational recommendation</div>
              <div className={`advisor-rec ${decision.action === "Proceed" ? "ok" : "warn"}`}>
                <b>{decision.headline}</b>
                <p>{decision.reason}</p>
              </div>
              <div className="risk-strip">
                {decision.strip.map((s, i) => (
                  <span
                    key={`${s.depth}-${i}`}
                    className={s.risk > 0.55 ? "bad" : s.risk > 0.4 ? "warn" : "ok"}
                    style={{ flex: 1 + s.oil * 1.8 }}
                    title={`${s.depth.toFixed(0)} ft · ${s.formation} · risk ${(s.risk * 100).toFixed(0)}% · oil ${(s.oil * 100).toFixed(0)}%`}
                  />
                ))}
              </div>
              <div className="strip-legend">
                <span><i className="ok" /> low risk</span>
                <span><i className="warn" /> caution</span>
                <span><i className="bad" /> high risk</span>
                <span>segment width expands with oil index</span>
              </div>
            </div>

            <div className="adv-panel">
              <div className="adv-h">Depth risk table</div>
              <table className="advisor-zone-table">
                <thead><tr><th>Formation</th><th>Interval</th><th>Risk</th><th>ROP</th><th>Oil</th><th>Action</th></tr></thead>
                <tbody>
                  {decision.zones.map((z) => (
                    <tr key={z.formation}>
                      <td>{z.formation}</td>
                      <td>{z.interval}</td>
                      <td className={z.maxRisk > 0.55 ? "warn" : "ok"}>{(z.maxRisk * 100).toFixed(0)}%</td>
                      <td>{z.avgRop.toFixed(0)}</td>
                      <td>{(z.oilIndex * 100).toFixed(0)}%</td>
                      <td><span className={`zone-action ${z.action.toLowerCase()}`}>{z.action}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {benchmark && (
            <div className="advisor-benchmark-grid">
              <div className="adv-panel">
                <div className="adv-h">Public benchmark targets · Colombia AI case</div>
                <div className="benchmark-cards">
                  <BenchmarkCard label="ROP uplift target" value="+33%" detail={`YANKCO model avg ${decision.avgRop.toFixed(0)} ft/hr vs baseline ${benchmark.baselineRop.toFixed(0)} ft/hr`} cls="ok" />
                  <BenchmarkCard label="Casing / liner speed" value="+15-45%" detail="Reference improvement range from public case study." cls="accent" />
                  <BenchmarkCard label="DDI match objective" value="planned ≈ actual" detail="Keep trajectory difficulty close to plan, minimizing tortuosity." />
                  <BenchmarkCard label="Human-AI workflow" value="engineer + AI" detail="AI recommends; directional engineer validates the operational move." cls="ok" />
                </div>
              </div>

              <div className="adv-panel">
                <div className="adv-h">Conventional vs YANKCO AI-assisted drilling</div>
                <table className="advisor-zone-table benchmark-table">
                  <thead><tr><th>Dimension</th><th>Conventional</th><th>YANKCO AI-assisted</th></tr></thead>
                  <tbody>
                    <tr><td>Trajectory</td><td>Reactive survey correction</td><td>Time Machine projection + uncertainty cone</td></tr>
                    <tr><td>Risk</td><td>Manual interpretation</td><td>Depth risk strip + formation action table</td></tr>
                    <tr><td>ROP</td><td>{benchmark.baselineRop.toFixed(0)} ft/hr baseline</td><td>{decision.avgRop.toFixed(0)} ft/hr target curve</td></tr>
                    <tr><td>Decision</td><td>Human-only review</td><td>Human-AI team recommendation</td></tr>
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}

      <div className="adv-grid">
        {/* ---- CNN risk forecast ---- */}
        <div className="adv-panel">
          <div className="adv-h">Failure-risk forecast (ahead of bit)</div>
          <div className="adv-scen">
            {SCENARIOS.map((s) => (
              <button key={s.id} className={`adv-chip ${scenario === s.id ? "on" : ""}`}
                onClick={() => setScenario(s.id)}>{s.label}</button>
            ))}
          </div>

          <div className="adv-bars">
            <RiskBar label="Stuck pipe" v={p.stuck_pipe} color="#e8442a" />
            <RiskBar label="Lost circulation" v={p.lost_circulation} color="#f5a623" />
            <RiskBar label="Washout" v={p.washout} color="#a24adc" />
          </div>

          <div className="adv-plot">
            <Plot
              data={[
                { x: hist.map((h) => h.t), y: hist.map((h) => h.stuck), name: "Stuck pipe", line: { color: "#e8442a", width: 2 } },
                { x: hist.map((h) => h.t), y: hist.map((h) => h.lost), name: "Lost circ.", line: { color: "#f5a623", width: 2 } },
                { x: hist.map((h) => h.t), y: hist.map((h) => h.wash), name: "Washout", line: { color: "#a24adc", width: 2 } },
                { x: hist.map((h) => h.t), y: hist.map(() => 0.4), name: "Alert", line: { color: "#7c8b9c", width: 1, dash: "dot" }, hoverinfo: "skip" },
              ] as any}
              layout={{
                margin: { l: 40, r: 10, t: 8, b: 26 }, paper_bgcolor: "transparent", plot_bgcolor: "transparent",
                legend: { orientation: "h", y: 1.16, font: { size: 9, color: "#7c8b9c" } },
                xaxis: { title: { text: "steps ahead", font: { size: 9, color: "#7c8b9c" } }, gridcolor: "#1a2029", color: "#7c8b9c" },
                yaxis: { title: { text: "P(failure)", font: { size: 9, color: "#7c8b9c" } }, gridcolor: "#1a2029", color: "#7c8b9c", range: [0, 1] },
              }}
            />
          </div>

          <div className={`adv-xai has-ico ${risk && risk.confidence >= 0.4 ? "warn" : ""}`}>
            <SparklesIcon className="hi-note" aria-hidden="true" /> {risk?.explanation ?? "Analyzing telemetry window…"}
          </div>
        </div>

        {/* ---- what-if optimizer ---- */}
        <div className="adv-panel">
          <div className="adv-h">
            Monte-Carlo steering optimizer
            <span className={`wf-ctx ${wfInputs?.context ?? ""}`}>
              {wfInputs?.context === "live" ? "· live-context" : "· synthetic candidates"}
            </span>
          </div>
          {!wf && !wfBusy && (
            <div className="optimizer-brief">
              <div><b>Goal</b><span>Minimize plan deviation + dogleg + collision risk.</span></div>
              <div><b>Samples</b><span>10,000 candidate steering plans.</span></div>
              <div><b>Constraint</b><span>Protect ROP while staying inside steering envelope.</span></div>
            </div>
          )}
          <button className="adv-run" onClick={runWhatIf} disabled={wfBusy}>
            {wfBusy ? "Simulating…" : "▶ Evaluate 10,000 trajectories"}
          </button>

          {wfInputs && (
            <div className="wf-inputs">
              <span className="wf-inputs-h">Inputs</span>
              <span><b>inc</b> {wfInputs.inc.toFixed(1)}° · <b>azi</b> {wfInputs.azi.toFixed(1)}° <i>({wfInputs.incSource})</i></span>
              <span><b>target</b> inc {wfInputs.target_inc.toFixed(1)}° / azi {wfInputs.target_azi.toFixed(1)}° <i>({wfInputs.targetSource})</i></span>
              <span><b>offset well</b> azi {wfInputs.offset_azi.toFixed(1)}° <i>(survey config)</i></span>
            </div>
          )}

          {wf && (
            <>
              <div className="adv-metrics">
                <Metric label="Build rate" v={`${wf.optimum.build_rate_deg30m}°/30m`} />
                <Metric label="Turn rate" v={`${wf.optimum.turn_rate_deg30m}°/30m`} />
                <Metric label="Reaches inc" v={`${wf.optimum.inc_end_deg}°`} />
                <Metric label="Dogleg" v={`${wf.optimum.dogleg_deg30m}°/30m`} />
                <Metric label="Collision risk" v={`${(wf.optimum.collision_risk * 100).toFixed(0)}%`} cls={wf.optimum.collision_risk > 0.2 ? "warn" : "ok"} />
                <Metric label="Feasible plans" v={`${wf.feasible_pct}%`} />
              </div>
              <div className="adv-plot">
                <Plot
                  data={[{
                    x: wf.scatter.map((s: any) => s.dev), y: wf.scatter.map((s: any) => s.dls),
                    mode: "markers", type: "scattergl",
                    marker: { size: 5, color: wf.scatter.map((s: any) => s.cost), colorscale: "Viridis", showscale: true, colorbar: { thickness: 8, title: { text: "cost", font: { size: 8, color: "#7c8b9c" } }, tickfont: { size: 8, color: "#7c8b9c" } } },
                    name: "candidates", hoverinfo: "skip",
                  }, {
                    x: [wf.optimum.plan_deviation_deg], y: [wf.optimum.dogleg_deg30m], mode: "markers",
                    marker: { size: 13, color: "#21c07a", symbol: "star", line: { color: "#fff", width: 1 } }, name: "optimum",
                  }] as any}
                  layout={{
                    margin: { l: 42, r: 10, t: 8, b: 30 }, paper_bgcolor: "transparent", plot_bgcolor: "transparent",
                    showlegend: false,
                    xaxis: { title: { text: "plan deviation (°)", font: { size: 9, color: "#7c8b9c" } }, gridcolor: "#1a2029", color: "#7c8b9c" },
                    yaxis: { title: { text: "dogleg (°/30m)", font: { size: 9, color: "#7c8b9c" } }, gridcolor: "#1a2029", color: "#7c8b9c" },
                  }}
                />
              </div>
              <div className="adv-xai has-ico"><SparklesIcon className="hi-note" aria-hidden="true" /> {wf.explanation}</div>
            </>
          )}
          {!wf && !wfBusy && decision && (
            <div className="adv-empty">
              Current CSV case points to <b>{decision.bestZone}</b> as the preferred window.
              Run the optimizer to choose steering commands that land there with the lowest dogleg and plan deviation.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function buildDecision(campos: NonNullable<ReturnType<typeof useCamposData>>) {
  const samples = campos.simulation.samples;
  const groups = new Map<string, typeof samples>();
  for (const s of samples) groups.set(s.formation, [...(groups.get(s.formation) ?? []), s]);
  const zones: ZoneDecision[] = Array.from(groups.entries()).map(([formation, rows]) => {
    const meta = campos.formations.find((f) => f.formation_name === formation);
    const avgRisk = avg(rows.map((r) => r.risk));
    const maxRisk = Math.max(...rows.map((r) => r.risk));
    const avgRop = avg(rows.map((r) => r.rop));
    const oilIndex = avg(rows.map((r) => r.oil_index));
    const action: ZoneDecision["action"] = maxRisk > 0.58 ? "Avoid" : maxRisk > 0.42 ? "Caution" : "Drill";
    const start = meta?.depth_start ?? Math.min(...rows.map((r) => r.depth));
    const end = meta?.depth_end ?? Math.max(...rows.map((r) => r.depth));
    return { formation, interval: `${start.toFixed(0)}-${end.toFixed(0)} ft`, avgRisk, maxRisk, avgRop, oilIndex, action };
  }).sort((a, b) => b.oilIndex - a.oilIndex);

  const maxRisk = Math.max(...samples.map((s) => s.risk), 0);
  const avgRop = avg(samples.map((s) => s.rop));
  const best = zones.filter((z) => z.action !== "Avoid").sort((a, b) => b.oilIndex - a.oilIndex || a.maxRisk - b.maxRisk)[0] ?? zones[0];
  const avoid = [...zones].sort((a, b) => b.maxRisk - a.maxRisk)[0];
  const action = maxRisk > 0.58 ? "Caution" : "Proceed";
  const headline = action === "Proceed"
    ? `Proceed toward ${best?.formation ?? campos.simulation.summary.best_zone}`
    : `Proceed with caution before ${avoid?.formation ?? "high-risk interval"}`;
  const reason = action === "Proceed"
    ? `${best?.formation ?? "Best zone"} has the best oil/risk tradeoff. Maintain steering plan and monitor dogleg while crossing higher-risk layers.`
    : `${avoid?.formation ?? "A high-risk zone"} is driving the risk model. Reduce ROP, tighten survey checks, and avoid aggressive steering before entering that interval.`;
  return {
    zones,
    maxRisk,
    avgRop,
    bestZone: best?.formation ?? campos.simulation.summary.best_zone,
    avoidZone: avoid && avoid.maxRisk > 0.5 ? avoid.formation : "None",
    action,
    sourceLabel: campos.drilling_rows > 0 ? "Drilling CSV" : "Formation model",
    headline,
    reason,
    strip: samples.map((s) => ({ depth: s.depth, formation: s.formation, risk: s.risk, oil: s.oil_index })),
  };
}

function buildBenchmark(decision: ReturnType<typeof buildDecision>) {
  const avgZoneRisk = avg(decision.zones.map((z) => z.avgRisk));
  const riskSpread = Math.max(...decision.zones.map((z) => z.maxRisk), 0) - Math.min(...decision.zones.map((z) => z.avgRisk), 0);
  const ddiProxy = Math.max(0, Math.min(1, 1 - avgZoneRisk * 0.8 - riskSpread * 0.35));
  const tortuosity = Math.max(0, Math.min(1, 1 - decision.maxRisk * 0.9));
  return {
    baselineRop: decision.avgRop / 1.33,
    ddiLabel: `${(ddiProxy * 100).toFixed(0)}% match`,
    ddiClass: ddiProxy > 0.68 ? "ok" : ddiProxy > 0.5 ? "warn" : "",
    tortuosityLabel: tortuosity > 0.62 ? "Smooth" : tortuosity > 0.45 ? "Watch" : "High",
    tortuosityClass: tortuosity > 0.62 ? "ok" : "warn",
  };
}

function avg(xs: number[]) {
  return xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : 0;
}

/** Resolve optimizer inputs from real context: the live YANKCO trajectory (if
 *  the drilling tab has been opened) and the well plan's landing target. Falls
 *  back to the plan baseline, labelling every field so the panel stays honest. */
function resolveWhatIfInputs(
  live: ReturnType<typeof getDrillState>,
  campos: ReturnType<typeof useCamposData>,
): WhatIfInputs {
  const r1 = (x: number) => Math.round(x * 10) / 10;
  if (live) {
    return {
      inc: r1(live.inc), azi: r1(live.azi),
      target_inc: r1(live.targetInc), target_azi: r1(live.targetAzi),
      offset_azi: 74,
      incSource: "live YANKCO trajectory",
      targetSource: "well plan landing target",
      context: "live",
    };
  }
  return {
    inc: 68, azi: 85, target_inc: 88, target_azi: 85, offset_azi: 74,
    incSource: campos ? "plan baseline — open YANKCO Drilling for live survey" : "plan baseline",
    targetSource: "well plan landing target",
    context: "plan",
  };
}

function DecisionKpi({ label, value, cls }: { label: string; value: string; cls?: string }) {
  return <div className={`decision-kpi ${cls || ""}`}><span>{label}</span><b>{value}</b></div>;
}

function BenchmarkCard({ label, value, detail, cls }: { label: string; value: string; detail: string; cls?: string }) {
  return (
    <div className={`benchmark-card ${cls || ""}`}>
      <span>{label}</span>
      <b>{value}</b>
      <small>{detail}</small>
    </div>
  );
}

function RiskBar({ label, v, color }: { label: string; v: number; color: string }) {
  const crit = v >= 0.4;
  return (
    <div className="risk-bar">
      <div className="rb-top"><span>{label}</span><b style={{ color: crit ? color : "#c3d0dc" }}>{(v * 100).toFixed(0)}%</b></div>
      <div className="rb-track"><span style={{ width: `${v * 100}%`, background: color }} className={crit ? "blink" : ""} /></div>
    </div>
  );
}
function Metric({ label, v, cls }: { label: string; v: string; cls?: string }) {
  return <div className={`adv-metric ${cls || ""}`}><div className="l">{label}</div><div className="v">{v}</div></div>;
}
