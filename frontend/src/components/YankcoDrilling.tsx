import { useEffect, useRef, useState } from "react";
import { SparklesIcon } from "@heroicons/react/24/outline";
import { Plot } from "./Plot";
import { api } from "../lib/api";
import { useCamposData } from "../lib/camposStore";
import { publishDrillState } from "../lib/drillStore";
import type { CamposData, TrajChannel, TrajectoryReply } from "../lib/types";

/**
 * YANKCO Autonomous Drilling — live dashboard.
 * Self-contained drilling simulation: the bit advances and the YANKCO platform
 * autonomously steers inclination
 * and azimuth onto the plan via closed-loop downlink commands, and surveys / dogleg
 * accumulate — mirroring "97% of the run steered autonomously".
 */

const START_MD = 843;      // sidetrack kick-off (m)
const TD = 2159;           // target depth (m)
const SURVEY_EVERY = 30;   // m

// planned trajectory (matches the case: build inclination, hold azimuth)
const planInc = (md: number) => (md <= START_MD ? 68 : md >= 1500 ? 88 : 68 + (20 * (md - START_MD)) / (1500 - START_MD));
const planAzi = (md: number) => 85 + 2 * Math.sin((md - START_MD) / 260);

interface Survey { md: number; tvd: number; inc: number; azi: number; dls: number; build: number; walk: number }

// take the trailing `n` points but cut at any backward jump in MD (the sim
// loops MD back to the kick-off at TD) so the regression only sees one run
function monotonicTail(rows: { md: number; a: number; p: number }[], n: number) {
  const tail = rows.slice(-n - 4);
  let start = 0;
  for (let i = 1; i < tail.length; i++) if (tail[i].md < tail[i - 1].md) start = i;
  return tail.slice(start).slice(-n).map((r) => ({ md: r.md, actual: r.a, plan: r.p }));
}

export function YankcoDrilling() {
  const campos = useCamposData();
  const camposRef = useRef<CamposData | null>(campos);
  const [, force] = useState(0);
  const [traj, setTraj] = useState<TrajectoryReply | null>(null);
  const st = useRef({
    md: START_MD, tvd: 611, inc: 68, azi: 85, tf: 125.8, duty: 16, rop: 24.6,
    dls: 1.2, commands: 0, blockPct: 0.62, cruise: true, dl: "Success",
    incSeries: [] as { md: number; a: number; p: number }[],
    aziSeries: [] as { md: number; a: number; p: number }[],
    dlsSeries: [] as { md: number; v: number }[],
    surveys: [] as Survey[],
    lastSurvey: START_MD, lastInc: 68, lastAzi: 85,
  });

  useEffect(() => { camposRef.current = campos; }, [campos]);

  useEffect(() => {
    const id = setInterval(() => {
      const s = st.current;
      const dt = 0.4;
      // bit advances at ROP (m/hr -> m/tick, sped up for the demo)
      const linked = camposRef.current;
      const linkedSamples = linked?.simulation.samples ?? [];
      if (linkedSamples.length > 0) {
        const progress = Math.max(0, Math.min(1, (s.md - START_MD) / (TD - START_MD)));
        const targetDepth = progress * linked!.simulation.summary.target_depth;
        const sample = linkedSamples.reduce((best, row) =>
          Math.abs(row.depth - targetDepth) < Math.abs(best.depth - targetDepth) ? row : best, linkedSamples[0]);
        s.rop = Math.max(4, sample.rop * 0.3048);
      } else {
        s.rop = 24.6 + 3.5 * Math.sin(Date.now() / 4000);
      }
      s.md += Math.max(2.5, (s.rop / 3600) * dt * 900);
      if (s.md >= TD) s.md = START_MD;   // loop the run

      // TVD from inclination (dTVD = dMD * cos(inc))
      s.tvd += 2.5 * Math.cos((s.inc * Math.PI) / 180);

      // YANKCO autonomously steers inc/azi onto the plan (closed loop)
      const pInc = planInc(s.md), pAzi = planAzi(s.md);
      s.inc += (pInc - s.inc) * 0.08 + (Math.random() - 0.5) * 0.05;
      s.azi += (pAzi - s.azi) * 0.08 + (Math.random() - 0.5) * 0.06;

      // toolface oscillates around the steering advisor; duty cycle & block move
      s.tf = 122 + 6 * Math.sin(Date.now() / 1500);
      s.duty = 16 + 8 * Math.max(0, Math.sin(Date.now() / 2600));
      s.blockPct = 0.5 + 0.35 * (0.5 + 0.5 * Math.sin(Date.now() / 5000));

      s.incSeries.push({ md: s.md, a: s.inc, p: pInc });
      s.aziSeries.push({ md: s.md, a: s.azi, p: pAzi });
      // dogleg severity from inc+azi change per 30 m
      const dInc = s.inc - s.lastInc, dAzi = s.azi - s.lastAzi;
      s.dls = Math.min(4, Math.abs(dInc) * 6 + Math.abs(dAzi) * 3 + 0.6);
      s.dlsSeries.push({ md: s.md, v: s.dls });
      s.lastInc = s.inc; s.lastAzi = s.azi;
      for (const arr of [s.incSeries, s.aziSeries, s.dlsSeries]) if (arr.length > 500) arr.shift();

      // new survey every 30 m + closed-loop steering command
      if (s.md - s.lastSurvey >= SURVEY_EVERY) {
        s.lastSurvey = s.md; s.commands += 1;
        s.surveys.unshift({
          md: s.md, tvd: s.tvd, inc: s.inc, azi: s.azi, dls: s.dls,
          build: (pInc - s.inc + Math.random() * 0.4) * 1.1, walk: (pAzi - s.azi) * 0.9,
        });
        if (s.surveys.length > 7) s.surveys.pop();
      }
      // publish live trajectory so other tabs (AI Advisor optimizer) can use
      // the real steering context instead of hard-coded inputs
      publishDrillState({
        t: Date.now(), md: s.md, tvd: s.tvd, inc: s.inc, azi: s.azi,
        planInc: pInc, planAzi: pAzi, targetInc: planInc(TD), targetAzi: planAzi(TD),
        rop: s.rop, dls: s.dls,
      });
      force((n) => n + 1);
    }, 400);
    return () => clearInterval(id);
  }, []);

  // Trajectory Time Machine: throttled multi-horizon projection ahead of bit
  useEffect(() => {
    let alive = true;
    const tick = async () => {
      const s = st.current;
      const inc = monotonicTail(s.incSeries, 24);
      const azi = monotonicTail(s.aziSeries, 24);
      if (inc.length < 8 || azi.length < 8) return;
      try {
        const r = await api.trajectory(inc, azi, 150);
        if (alive) setTraj(r);
      } catch { /* ignore */ }
    };
    tick();
    const id = setInterval(tick, 1600);
    return () => { alive = false; clearInterval(id); };
  }, []);

  const s = st.current;
  const currentSample = campos ? sampleAtMd(campos, s.md) : null;
  const chOf = (kind: "inc" | "azi"): TrajChannel | undefined =>
    traj?.channels.find((c) => c.kind === kind && !c.error);
  const chart = (rows: { md: number; a: number; p: number }[], title: string, unit: string,
                 colA: string, cone: string, ch?: TrajChannel) => {
    const proj = ch?.projection ?? [];
    const px = ch ? [ch.md_now, ...proj.map((p) => p.md)] : [];
    const plo = ch ? [ch.value_now, ...proj.map((p) => p.lo)] : [];
    const phi = ch ? [ch.value_now, ...proj.map((p) => p.hi)] : [];
    const pmid = ch ? [ch.value_now, ...proj.map((p) => p.value)] : [];
    const diverging = ch?.plan?.status === "diverging";
    return (
      <div className="lgx-panel">
        <div className="lgx-h">
          {title}
          {ch && (
            <span className={`lgx-tm-tag ${diverging ? "warn" : "ok"}`}>
              ⏳ proj→{ch.projected_at_horizon.value.toFixed(1)}° · {ch.confidence.toFixed(0)}%
            </span>
          )}
        </div>
        <div style={{ height: 150 }}>
          <Plot
            data={[
              { x: rows.map((r) => r.md), y: rows.map((r) => r.p), name: "Plan", line: { color: "#7c8b9c", width: 1, dash: "dot" }, hoverinfo: "skip" },
              { x: rows.map((r) => r.md), y: rows.map((r) => r.a), name: "Actual", line: { color: colA, width: 2 } },
              ...(ch ? [
                { x: px, y: plo, line: { width: 0 }, mode: "lines", hoverinfo: "skip", showlegend: false },
                { x: px, y: phi, fill: "tonexty", fillcolor: cone, line: { width: 0 }, mode: "lines", name: "Uncertainty cone", hoverinfo: "skip", showlegend: false },
                { x: px, y: pmid, mode: "lines", line: { color: diverging ? "#f5a623" : colA, width: 1.6, dash: "dash" }, name: "Projection", hoverinfo: "skip" },
              ] : []),
            ] as any}
            layout={{
              margin: { l: 40, r: 8, t: 6, b: 22 }, paper_bgcolor: "transparent", plot_bgcolor: "transparent",
              showlegend: false,
              xaxis: { gridcolor: "#141b24", color: "#5f6f80", tickfont: { size: 8 } },
              yaxis: { title: { text: unit, font: { size: 8, color: "#5f6f80" } }, gridcolor: "#141b24", color: "#5f6f80", tickfont: { size: 8 } },
            }}
          />
        </div>
      </div>
    );
  };

  return (
    <div className="yankco-live">
      {/* status bar */}
      <div className="lgx-bar">
        <span className="lgx-brand">◆ YANKCO</span>
        <span className="mono">Yankco-3.0.5 · Client A · Well A</span>
        <span className="lgx-chip on">DRILLING</span>
        {campos && <span className="lgx-chip csv">CAMPOS CSV LINKED</span>}
        <span className="mono">Tool <b>Y-Steer RSS</b></span>
        <Stat label="Bit Depth" v={`${s.md.toFixed(0)} m`} />
        <Stat label="TVD" v={`${s.tvd.toFixed(0)} m`} />
        <Stat label="Toolface" v={`${s.tf.toFixed(1)}°`} />
        <Stat label="Duty Cycle" v={`${s.duty.toFixed(0)}%`} />
        <Stat label="ROP" v={`${s.rop.toFixed(1)} m/hr`} />
        <span className="lgx-chip on" style={{ marginLeft: "auto" }}>DL {s.dl}</span>
        <span className="lgx-brand red">YANKCO</span>
      </div>

      {campos && (
        <div className="lgx-csv-link">
          <b>YANKCO Drilling is reading loaded CSV data</b>
          <span>{campos.formations.length} formations</span>
          <span>{campos.drilling_rows} drilling rows</span>
          <span>{campos.simulation.samples.length} future samples</span>
          <span>source: {campos.drilling_rows > 0 ? "drilling CSV" : "formation model fallback"}</span>
        </div>
      )}

      <div className="lgx-grid">
        {/* left column: gauges + cruise + surveys */}
        <div className="lgx-col">
          <div className="lgx-panel gauges">
            <Toolface tf={s.tf} />
            <Donut pct={s.duty} label="Duty Cycle" />
            <Block pct={s.blockPct} />
          </div>

          <div className="lgx-panel">
            <div className="lgx-h">Cruise Control · Autonomous</div>
            <div className="lgx-cruise">
              <Cell label="Inc Target" v={`${planInc(s.md).toFixed(2)}°`} />
              <Cell label="Azi Target" v={`${planAzi(s.md).toFixed(2)}°`} />
              <Cell label="Inc Cruise" v="ON" cls="on" />
              <Cell label="Azi Cruise" v="ON" cls="on" />
              <Cell label="Vert Cruise" v="ON" cls="on" />
              <Cell label="DL Commands" v={`${s.commands}`} cls="accent" />
            </div>
            <div className="lgx-auto">YANKCO steering autonomously — closed-loop downlink to Y-Steer RSS</div>
          </div>

          <div className="lgx-panel">
            <div className="lgx-h">Surveys</div>
            <table className="lgx-table">
              <thead><tr><th>MD</th><th>TVD</th><th>Inc</th><th>Azi</th><th>DLS</th><th>Build</th><th>Walk</th></tr></thead>
              <tbody>
                {s.surveys.map((r, i) => (
                  <tr key={i}>
                    <td>{r.md.toFixed(0)}</td><td>{r.tvd.toFixed(0)}</td><td>{r.inc.toFixed(2)}</td>
                    <td>{r.azi.toFixed(2)}</td><td>{r.dls.toFixed(2)}</td>
                    <td>{r.build.toFixed(2)}</td><td>{r.walk.toFixed(2)}</td>
                  </tr>
                ))}
                {s.surveys.length === 0 && <tr><td colSpan={7} style={{ color: "#5f6f80" }}>acquiring…</td></tr>}
              </tbody>
            </table>
          </div>

          <LeftDataCards data={campos} sample={currentSample} traj={traj} md={s.md} dls={s.dls} rop={s.rop} />
        </div>

        {/* right column: projection charts */}
        <div className="lgx-col">
          <div className="lgx-kpis">
            <Kpi label="Bit Depth" v={`${s.md.toFixed(0)} m`} />
            <Kpi label="Inc Corr" v={(planInc(s.md) - s.inc).toFixed(1)} />
            <Kpi label="Azi Corr" v={(planAzi(s.md) - s.azi).toFixed(1)} />
            <Kpi label="Dogleg" v={`${s.dls.toFixed(2)}°/30m`} cls={s.dls > 3 ? "warn" : "ok"} />
            <Kpi label="To TD" v={`${(TD - s.md).toFixed(0)} m`} />
          </div>
          {campos && <CamposLinkedDrilling data={campos} />}
          {traj && <TimeMachine traj={traj} />}
          {chart(s.incSeries, "Inclination (Config Mode: TVD Control)", "inc °", "#e8442a", "rgba(232,68,42,0.13)", chOf("inc"))}
          {chart(s.aziSeries, "Azimuth (Config Mode: N/E Control)", "azi °", "#2a9df4", "rgba(42,157,244,0.13)", chOf("azi"))}
          <div className="lgx-panel">
            <div className="lgx-h">Dog-Leg Severity</div>
            <div style={{ height: 140 }}>
              <Plot
                data={[{ x: s.dlsSeries.map((r) => r.md), y: s.dlsSeries.map((r) => r.v), name: "DLS", line: { color: "#f5a623", width: 2 }, fill: "tozeroy", fillcolor: "rgba(245,166,35,0.12)" }] as any}
                layout={{ margin: { l: 40, r: 8, t: 6, b: 22 }, paper_bgcolor: "transparent", plot_bgcolor: "transparent", showlegend: false,
                  xaxis: { gridcolor: "#141b24", color: "#5f6f80", tickfont: { size: 8 } },
                  yaxis: { title: { text: "°/30m", font: { size: 8, color: "#5f6f80" } }, gridcolor: "#141b24", color: "#5f6f80", tickfont: { size: 8 }, rangemode: "tozero" } }}
              />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

function sampleAtMd(data: CamposData, mdM: number) {
  const samples = data.simulation.samples;
  if (samples.length === 0) return null;
  const progress = Math.max(0, Math.min(1, (mdM - START_MD) / (TD - START_MD)));
  const depthFt = progress * data.simulation.summary.target_depth;
  return samples.reduce((best, row) =>
    Math.abs(row.depth - depthFt) < Math.abs(best.depth - depthFt) ? row : best, samples[0]);
}

function LeftDataCards({
  data, sample, traj, md, dls, rop,
}: {
  data: CamposData | null;
  sample: ReturnType<typeof sampleAtMd>;
  traj: TrajectoryReply | null;
  md: number;
  dls: number;
  rop: number;
}) {
  const inc = traj?.channels.find((c) => c.kind === "inc" && !c.error);
  const azi = traj?.channels.find((c) => c.kind === "azi" && !c.error);
  const source = data ? (data.drilling_rows > 0 ? "Drilling CSV" : "Formation model") : "Synthetic run";
  const verdict = traj?.plan_verdict === "diverging" ? "Diverging" : traj?.plan_verdict === "on-plan" ? "On plan" : "Acquiring";
  const verdictCls = traj?.plan_verdict === "diverging" ? "warn" : traj?.plan_verdict === "on-plan" ? "on" : "";
  return (
    <div className="lgx-panel lgx-data-panel">
      <div className="lgx-h">Operational data cards</div>
      <div className="lgx-data-grid">
        <DataCard label="Data source" value={source} hint={data ? `${data.formations.length} layers · ${data.drilling_rows} rows` : "load CSV in AI Memory"} cls="accent" />
        <DataCard label="Current depth" value={`${md.toFixed(0)} m`} hint={sample ? `${sample.depth.toFixed(0)} ft model depth` : "live measured depth"} />
        <DataCard label="Formation now" value={sample?.formation ?? "—"} hint={sample ? `oil ${(sample.oil_index * 100).toFixed(0)}% · risk ${(sample.risk * 100).toFixed(0)}%` : "waiting for CSV"} cls={sample && sample.risk > 0.55 ? "warn" : "on"} />
        <DataCard label="ROP response" value={`${rop.toFixed(1)} m/hr`} hint={sample ? `${sample.rop.toFixed(0)} ft/hr from linked curve` : "synthetic live curve"} cls="on" />
        <DataCard label="Time Machine" value={verdict} hint={traj ? `${traj.overall_confidence.toFixed(0)}% confidence` : "collecting survey history"} cls={verdictCls} />
        <DataCard label="DLS watch" value={`${dls.toFixed(2)}°/30m`} hint={dls > 3 ? "high dogleg attention" : "within steering band"} cls={dls > 3 ? "warn" : "on"} />
        <DataCard label="Inc projection" value={inc ? `${inc.projected_at_horizon.value.toFixed(1)}°` : "—"} hint={inc ? `${inc.short.rate_per30 > 0 ? "+" : ""}${inc.short.rate_per30.toFixed(2)}°/30m short trend` : "waiting"} />
        <DataCard label="Azi projection" value={azi ? `${azi.projected_at_horizon.value.toFixed(1)}°` : "—"} hint={azi ? `${azi.short.rate_per30 > 0 ? "+" : ""}${azi.short.rate_per30.toFixed(2)}°/30m short trend` : "waiting"} />
      </div>
      <div className={`lgx-data-note${data ? "" : " cta-blink"}`}>
        {data
          ? `Best zone: ${data.simulation.summary.best_zone} · target ${data.simulation.summary.target_depth.toLocaleString()} ft · max risk ${(data.simulation.summary.max_risk * 100).toFixed(0)}%.`
          : "→ Load a formation/drilling CSV in AI Memory to turn these cards into Campos-driven simulation data."}
      </div>
      {data && sample && <MiniCsvCharts data={data} currentDepth={sample.depth} />}
    </div>
  );
}

function DataCard({ label, value, hint, cls }: { label: string; value: string; hint: string; cls?: string }) {
  return (
    <div className={`lgx-data-card ${cls || ""}`}>
      <span>{label}</span>
      <b>{value}</b>
      <small>{hint}</small>
    </div>
  );
}

function MiniCsvCharts({ data, currentDepth }: { data: CamposData; currentDepth: number }) {
  const samples = data.simulation.samples;
  return (
    <div className="lgx-mini-charts">
      <MiniLine
        title="ROP by depth"
        unit="ft/hr"
        color="#21c07a"
        currentDepth={currentDepth}
        rows={samples.map((s) => ({ x: s.depth, y: s.rop }))}
      />
      <MiniLine
        title="Risk by depth"
        unit="%"
        color="#e8442a"
        currentDepth={currentDepth}
        rows={samples.map((s) => ({ x: s.depth, y: s.risk * 100 }))}
      />
      <MiniLine
        title="Oil index"
        unit="%"
        color="#2a9df4"
        currentDepth={currentDepth}
        rows={samples.map((s) => ({ x: s.depth, y: s.oil_index * 100 }))}
      />
    </div>
  );
}

function MiniLine({
  title, unit, color, rows, currentDepth,
}: {
  title: string;
  unit: string;
  color: string;
  rows: { x: number; y: number }[];
  currentDepth: number;
}) {
  const w = 300, h = 72, pad = 8;
  if (rows.length < 2) return null;
  const xs = rows.map((r) => r.x), ys = rows.map((r) => r.y);
  const minX = Math.min(...xs), maxX = Math.max(...xs);
  const minY = Math.min(...ys), maxY = Math.max(...ys);
  const sx = (x: number) => pad + ((x - minX) / Math.max(1e-9, maxX - minX)) * (w - pad * 2);
  const sy = (y: number) => h - pad - ((y - minY) / Math.max(1e-9, maxY - minY)) * (h - pad * 2);
  const points = rows.map((r) => `${sx(r.x).toFixed(1)},${sy(r.y).toFixed(1)}`).join(" ");
  const cx = Math.max(pad, Math.min(w - pad, sx(currentDepth)));
  const nearest = rows.reduce((best, row) =>
    Math.abs(row.x - currentDepth) < Math.abs(best.x - currentDepth) ? row : best, rows[0]);
  return (
    <div className="lgx-mini-chart">
      <div className="lgx-mini-head">
        <span>{title}</span>
        <b>{nearest.y.toFixed(0)} {unit}</b>
      </div>
      <svg viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none">
        <line x1={pad} y1={h - pad} x2={w - pad} y2={h - pad} />
        <line x1={pad} y1={pad} x2={pad} y2={h - pad} />
        <polyline points={points} fill="none" stroke={color} strokeWidth="2.2" />
        <line className="cursor" x1={cx} y1={pad} x2={cx} y2={h - pad} />
        <circle cx={cx} cy={sy(nearest.y)} r="3.2" fill={color} />
      </svg>
    </div>
  );
}

function CamposLinkedDrilling({ data }: { data: CamposData }) {
  const samples = data.simulation.samples;
  const summary = data.simulation.summary;
  return (
    <div className="lgx-panel">
      <div className="lgx-h">Loaded CSV drilling response</div>
      <div className="lgx-csv-metrics">
        <Cell label="Source" v={data.drilling_rows > 0 ? "DRILL CSV" : "FORMATION"} cls="accent" />
        <Cell label="Target" v={`${summary.target_depth.toLocaleString()} ft`} />
        <Cell label="Max Risk" v={`${(summary.max_risk * 100).toFixed(0)}%`} cls={summary.max_risk > 0.55 ? "warn" : "on"} />
        <Cell label="Best Zone" v={summary.best_zone} cls="on" />
      </div>
      <div style={{ height: 170, marginTop: 8 }}>
        <Plot
          data={[
            { x: samples.map((r) => r.depth), y: samples.map((r) => r.rop), name: "ROP ft/hr", line: { color: "#21c07a", width: 2 } },
            { x: samples.map((r) => r.depth), y: samples.map((r) => r.risk * 100), name: "Risk %", yaxis: "y2", line: { color: "#e8442a", width: 2 } },
            { x: samples.map((r) => r.depth), y: samples.map((r) => r.oil_index * 100), name: "Oil index", yaxis: "y2", line: { color: "#2a9df4", width: 2, dash: "dot" } },
          ] as any}
          layout={{
            margin: { l: 40, r: 42, t: 8, b: 24 },
            paper_bgcolor: "transparent",
            plot_bgcolor: "transparent",
            legend: { orientation: "h", y: 1.18, font: { size: 9, color: "#7c8b9c" } },
            xaxis: { gridcolor: "#141b24", color: "#5f6f80", tickfont: { size: 8 } },
            yaxis: { title: { text: "ROP", font: { size: 8, color: "#5f6f80" } }, gridcolor: "#141b24", color: "#5f6f80", tickfont: { size: 8 } },
            yaxis2: { title: { text: "%", font: { size: 8, color: "#5f6f80" } }, overlaying: "y", side: "right", range: [0, 100], color: "#5f6f80", tickfont: { size: 8 } },
          }}
        />
      </div>
    </div>
  );
}

function TimeMachine({ traj }: { traj: TrajectoryReply }) {
  const verdict = traj.plan_verdict;
  const vcls = verdict === "diverging" ? "warn" : verdict === "on-plan" ? "ok" : "";
  const vlabel = verdict === "diverging" ? "DIVERGING FROM PLAN"
    : verdict === "on-plan" ? "ON PLAN" : "TREND UNCLEAR";
  return (
    <div className={`lgx-panel lgx-tm ${vcls}`}>
      <div className="lgx-h">
        ⏳ Trajectory Time Machine
        <span className="lgx-tm-sub">multi-horizon projection · {traj.horizon_m.toFixed(0)} m ahead</span>
        <span className={`lgx-tm-verdict ${vcls}`}>{vlabel} · {traj.overall_confidence.toFixed(0)}% conf</span>
      </div>
      <div className="lgx-tm-compass">
        {traj.channels.filter((c) => !c.error).map((c) => (
          <div key={c.kind} className="lgx-tm-ch">
            <span className="lbl">{c.name}</span>
            <span className="badges">{c.compass.badges.join(" ")}</span>
            <span className="sig">{c.compass.signal}</span>
          </div>
        ))}
      </div>
      <div className="lgx-tm-xai has-ico"><SparklesIcon className="hi-note" aria-hidden="true" /> {traj.explanation}</div>
    </div>
  );
}

function Stat({ label, v }: { label: string; v: string }) {
  return <span className="lgx-stat"><span className="l">{label}</span><b>{v}</b></span>;
}
function Cell({ label, v, cls }: { label: string; v: string; cls?: string }) {
  return <div className={`lgx-cell ${cls || ""}`}><span>{label}</span><b>{v}</b></div>;
}
function Kpi({ label, v, cls }: { label: string; v: string; cls?: string }) {
  return <div className={`lgx-kpi ${cls || ""}`}><div className="l">{label}</div><div className="v">{v}</div></div>;
}

function Toolface({ tf }: { tf: number }) {
  const rad = ((tf - 90) * Math.PI) / 180, r = 52;
  const x = 62 + r * Math.cos(rad), y = 62 + r * Math.sin(rad);
  const ticks = Array.from({ length: 12 }, (_, i) => i * 30);
  return (
    <svg viewBox="0 0 124 124" className="lgx-svg">
      <circle cx="62" cy="62" r="58" fill="none" stroke="#1c2735" strokeWidth="1" />
      <circle cx="62" cy="62" r="52" fill="none" stroke="#243444" strokeWidth="1" />
      {ticks.map((t) => {
        const a = ((t - 90) * Math.PI) / 180;
        return <line key={t} x1={62 + 52 * Math.cos(a)} y1={62 + 52 * Math.sin(a)} x2={62 + 58 * Math.cos(a)} y2={62 + 58 * Math.sin(a)} stroke="#3a4d61" strokeWidth="1" />;
      })}
      <text x="62" y="14" fill="#5f6f80" fontSize="7" textAnchor="middle">HS</text>
      <text x="62" y="116" fill="#5f6f80" fontSize="7" textAnchor="middle">LS</text>
      <line x1="62" y1="62" x2={x} y2={y} stroke="#21c07a" strokeWidth="2.5" />
      <circle cx="62" cy="62" r="4" fill="#21c07a" />
      <text x="62" y="80" fill="#21c07a" fontSize="12" textAnchor="middle" fontFamily="monospace">{tf.toFixed(1)}°L</text>
      <text x="62" y="92" fill="#5f6f80" fontSize="6.5" textAnchor="middle">GRAVITY TOOLFACE</text>
    </svg>
  );
}

function Donut({ pct, label }: { pct: number; label: string }) {
  const R = 40, C = 2 * Math.PI * R, on = (pct / 100) * C;
  return (
    <svg viewBox="0 0 110 110" className="lgx-svg">
      <circle cx="55" cy="55" r={R} fill="none" stroke="#1c2735" strokeWidth="9" />
      <circle cx="55" cy="55" r={R} fill="none" stroke="#21c07a" strokeWidth="9"
        strokeDasharray={`${on} ${C - on}`} strokeDashoffset={C / 4} transform="rotate(-90 55 55)" strokeLinecap="round" />
      <text x="55" y="52" fill="#e6edf3" fontSize="17" textAnchor="middle" fontFamily="monospace">{pct.toFixed(0)}%</text>
      <text x="55" y="66" fill="#5f6f80" fontSize="7" textAnchor="middle">{label}</text>
    </svg>
  );
}

function Block({ pct }: { pct: number }) {
  return (
    <svg viewBox="0 0 40 124" className="lgx-svg" style={{ width: 40 }}>
      <text x="20" y="10" fill="#5f6f80" fontSize="7" textAnchor="middle">Block</text>
      <rect x="12" y="16" width="16" height="96" rx="3" fill="#0e141d" stroke="#243444" />
      <rect x="12" y={16 + 96 * (1 - pct)} width="16" height={96 * pct} rx="3" fill="#2a9df4" opacity="0.85" />
    </svg>
  );
}
