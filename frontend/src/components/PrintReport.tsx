import type { CamposData, CamposFormation, CamposSample, Snapshot } from "../lib/types";

/**
 * PrintReport — a full geoscientific / operational report rendered as inline SVG
 * so it prints cleanly (Plotly's canvas/WebGL charts do not survive window.print()).
 *
 * Renders on screen only inside @media print via the `.print-report` wrapper.
 * Structure:
 *   1. Executive summary (KPI band)
 *   2. Well integrity / live packer state
 *   3. Composite well-log (lithology · porosity+perm · saturations · pressure+temp)
 *   4. Formation evaluation table (all petrophysical data)
 *   5. Drilling performance forecast (ROP · risk · oil index vs depth)
 *   6. Best-zone assessment & recommendation
 *   7. Engineering note
 */

// ---------- helpers ----------

const LITHO: { match: (n: string, t: string) => boolean; color: string; hatch?: string }[] = [
  { match: (n) => n.includes("sand"), color: "#e8c96a" },
  { match: (n) => n.includes("shale") || n.includes("clay"), color: "#8a9384" },
  { match: (n) => n.includes("salt") || n.includes("halite"), color: "#dbe7ef" },
  { match: (n) => n.includes("lime") || n.includes("carbon") || n.includes("chalk"), color: "#7fb0cd" },
  { match: (n) => n.includes("silt"), color: "#c9ad78" },
  { match: (n) => n.includes("marl"), color: "#a9bd97" },
  { match: (n) => n.includes("dolo"), color: "#b7a6d6" },
  { match: (n) => n.includes("coal"), color: "#2b2b2b" },
];
function lithoColor(name: string, type: string): string {
  const n = (name || "").toLowerCase();
  const t = (type || "").toLowerCase();
  const hit = LITHO.find((l) => l.match(n, t) || l.match(t, n));
  return hit ? hit.color : "#b9b9b9";
}

const num = (v: number, d = 0) => (Number.isFinite(v) ? v.toLocaleString(undefined, { maximumFractionDigits: d, minimumFractionDigits: d }) : "—");

function niceTicks(min: number, max: number, count = 5): number[] {
  if (!(max > min)) return [min];
  const span = max - min;
  const step0 = span / count;
  const mag = Math.pow(10, Math.floor(Math.log10(step0)));
  const norm = step0 / mag;
  const step = (norm >= 5 ? 5 : norm >= 2 ? 2 : 1) * mag;
  const start = Math.ceil(min / step) * step;
  const out: number[] = [];
  for (let v = start; v <= max + 1e-9; v += step) out.push(Math.round(v * 1000) / 1000);
  return out;
}

// ---------- composite well log (depth vertical) ----------

const CL = { W: 700, H: 560, top: 34, bottom: 22, gutter: 48 };

function CompositeLog({ data }: { data: CamposData }) {
  const forms = [...data.formations].sort((a, b) => a.depth_start - b.depth_start);
  const samples = data.simulation.samples;
  if (forms.length === 0) return null;

  const dmin = Math.min(forms[0].depth_start, samples[0]?.depth ?? forms[0].depth_start);
  const dmax = Math.max(...forms.map((f) => f.depth_end), ...samples.map((s) => s.depth), 0);
  const plotTop = CL.top;
  const plotH = CL.H - CL.top - CL.bottom;
  const yOf = (d: number) => plotTop + ((d - dmin) / (dmax - dmin || 1)) * plotH;

  // track geometry
  const x0 = CL.gutter;
  const trackW = [176, 150, 150, 176];
  const gap = 0;
  const trackX: number[] = [];
  let acc = x0;
  for (const w of trackW) { trackX.push(acc); acc += w + gap; }

  const maxPor = Math.max(0.01, ...forms.map((f) => f.porosity));
  const logPerm = (k: number) => Math.log10(Math.max(k, 0.01) + 1);
  const maxLP = Math.max(0.1, ...forms.map((f) => logPerm(f.permeability)));

  const sampleCurve = (pick: (s: CamposSample) => number, tx: number, tw: number, pad = 10) => {
    const vs = samples.map(pick);
    const lo = Math.min(...vs), hi = Math.max(...vs);
    const xa = tx + pad, xb = tx + tw - pad;
    const xf = (v: number) => xa + ((v - lo) / (hi - lo || 1)) * (xb - xa);
    const pts = samples.map((s) => `${xf(pick(s)).toFixed(1)},${yOf(s.depth).toFixed(1)}`).join(" ");
    return { pts, lo, hi };
  };

  const depthTicks = niceTicks(dmin, dmax, 8);
  const headerY = plotTop - 8;

  return (
    <svg viewBox={`0 0 ${CL.W} ${CL.H}`} width="100%" style={{ maxHeight: 600 }} className="pr-svg">
      {/* depth grid */}
      {depthTicks.map((d) => (
        <g key={`dt${d}`}>
          <line x1={x0} y1={yOf(d)} x2={acc} y2={yOf(d)} stroke="#e4e4e4" strokeWidth={0.8} />
          <text x={x0 - 5} y={yOf(d) + 3} fontSize={8} textAnchor="end" fill="#555">{num(d)}</text>
        </g>
      ))}
      <text x={12} y={plotTop - 12} fontSize={8.5} fill="#333" fontWeight={700}>DEPTH (ft)</text>

      {/* Track 1: lithology */}
      <text x={trackX[0]} y={headerY} fontSize={9} fontWeight={700} fill="#222">LITHOLOGY</text>
      {forms.map((f, i) => {
        const yt = yOf(f.depth_start), yb = yOf(f.depth_end);
        const h = Math.max(2, yb - yt);
        const isBest = f.formation_name === data.simulation.summary.best_zone;
        return (
          <g key={`li${i}`}>
            <rect x={trackX[0]} y={yt} width={trackW[0]} height={h} fill={lithoColor(f.formation_name, f.formation_type)} stroke="#333" strokeWidth={0.6} />
            {isBest && <rect x={trackX[0]} y={yt} width={trackW[0]} height={h} fill="none" stroke="#d73520" strokeWidth={2} />}
            {h > 12 && (
              <text x={trackX[0] + trackW[0] / 2} y={(yt + yb) / 2 + 3} fontSize={8.5} textAnchor="middle" fill="#1a1a1a" fontWeight={600}>
                {f.formation_name}{isBest ? " ★" : ""}
              </text>
            )}
          </g>
        );
      })}

      {/* Track 2: porosity (bar) + permeability (line) */}
      <text x={trackX[1] + 4} y={headerY} fontSize={9} fontWeight={700} fill="#222">POROSITY / PERM</text>
      <text x={trackX[1] + 4} y={headerY + 9} fontSize={7} fill="#b8860b">■ φ (0–{(maxPor * 100).toFixed(0)}%)</text>
      <text x={trackX[1] + 74} y={headerY + 9} fontSize={7} fill="#1c6ea4">— k (log mD)</text>
      <rect x={trackX[1]} y={plotTop} width={trackW[1]} height={plotH} fill="#fbfbf7" stroke="#ddd" strokeWidth={0.6} />
      {forms.map((f, i) => {
        const yt = yOf(f.depth_start), yb = yOf(f.depth_end);
        const w = (f.porosity / maxPor) * (trackW[1] - 4);
        return <rect key={`po${i}`} x={trackX[1] + 1} y={yt} width={Math.max(0, w)} height={Math.max(1, yb - yt)} fill="rgba(184,134,11,0.45)" stroke="#b8860b" strokeWidth={0.4} />;
      })}
      <polyline
        points={forms.flatMap((f) => {
          const x = trackX[1] + (logPerm(f.permeability) / maxLP) * (trackW[1] - 4);
          return [`${x.toFixed(1)},${yOf(f.depth_start).toFixed(1)}`, `${x.toFixed(1)},${yOf(f.depth_end).toFixed(1)}`];
        }).join(" ")}
        fill="none" stroke="#1c6ea4" strokeWidth={1.4}
      />

      {/* Track 3: saturations */}
      <text x={trackX[2] + 4} y={headerY} fontSize={9} fontWeight={700} fill="#222">SATURATIONS</text>
      <text x={trackX[2] + 4} y={headerY + 9} fontSize={7} fill="#2f9e5f">■ oil</text>
      <text x={trackX[2] + 40} y={headerY + 9} fontSize={7} fill="#2a6fb0">■ water</text>
      <text x={trackX[2] + 88} y={headerY + 9} fontSize={7} fill="#d9822b">■ gas</text>
      {forms.map((f, i) => {
        const yt = yOf(f.depth_start), yb = yOf(f.depth_end);
        const h = Math.max(1, yb - yt);
        const tot = f.oil_saturation + f.water_saturation + f.gas_saturation || 1;
        const wo = (f.oil_saturation / tot) * trackW[2];
        const ww = (f.water_saturation / tot) * trackW[2];
        const wg = (f.gas_saturation / tot) * trackW[2];
        return (
          <g key={`sa${i}`}>
            <rect x={trackX[2]} y={yt} width={wo} height={h} fill="#2f9e5f" />
            <rect x={trackX[2] + wo} y={yt} width={ww} height={h} fill="#2a6fb0" />
            <rect x={trackX[2] + wo + ww} y={yt} width={wg} height={h} fill="#d9822b" />
            <line x1={trackX[2]} y1={yb} x2={trackX[2] + trackW[2]} y2={yb} stroke="#fff" strokeWidth={0.5} />
          </g>
        );
      })}
      <rect x={trackX[2]} y={plotTop} width={trackW[2]} height={plotH} fill="none" stroke="#ddd" strokeWidth={0.6} />

      {/* Track 4: pressure + temperature (sample curves) */}
      <text x={trackX[3] + 4} y={headerY} fontSize={9} fontWeight={700} fill="#222">PRESSURE / TEMP</text>
      {samples.length > 1 && (() => {
        const p = sampleCurve((s) => s.pressure, trackX[3], trackW[3]);
        const t = sampleCurve((s) => s.temperature, trackX[3], trackW[3]);
        return (
          <g>
            <text x={trackX[3] + 4} y={headerY + 9} fontSize={7} fill="#c0392b">— P {num(p.lo)}–{num(p.hi)} psi</text>
            <text x={trackX[3] + 96} y={headerY + 9} fontSize={7} fill="#e67e22">— T °F</text>
            <rect x={trackX[3]} y={plotTop} width={trackW[3]} height={plotH} fill="#fbfbf7" stroke="#ddd" strokeWidth={0.6} />
            <polyline points={p.pts} fill="none" stroke="#c0392b" strokeWidth={1.4} />
            <polyline points={t.pts} fill="none" stroke="#e67e22" strokeWidth={1.4} strokeDasharray="3 2" />
          </g>
        );
      })()}
    </svg>
  );
}

// ---------- horizontal chart (drilling performance) ----------

function DepthChart({ samples }: { samples: CamposSample[] }) {
  const W = 700, H = 240, m = { l: 46, r: 46, t: 16, b: 30 };
  if (samples.length < 2) return null;
  const xs = samples.map((s) => s.depth);
  const xmin = Math.min(...xs), xmax = Math.max(...xs);
  const xf = (d: number) => m.l + ((d - xmin) / (xmax - xmin || 1)) * (W - m.l - m.r);

  const rop = samples.map((s) => s.rop);
  const ropMax = Math.max(...rop, 1);
  const yRop = (v: number) => H - m.b - (v / ropMax) * (H - m.t - m.b);
  const yPct = (v: number) => H - m.b - v * (H - m.t - m.b); // 0..1

  const line = (pick: (s: CamposSample) => number, y: (v: number) => number) =>
    samples.map((s) => `${xf(s.depth).toFixed(1)},${y(pick(s)).toFixed(1)}`).join(" ");

  const xticks = niceTicks(xmin, xmax, 7);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" className="pr-svg">
      {/* left axis: ROP */}
      {niceTicks(0, ropMax, 4).map((v) => (
        <g key={`r${v}`}>
          <line x1={m.l} y1={yRop(v)} x2={W - m.r} y2={yRop(v)} stroke="#eee" strokeWidth={0.8} />
          <text x={m.l - 5} y={yRop(v) + 3} fontSize={8} textAnchor="end" fill="#21a06a">{num(v)}</text>
        </g>
      ))}
      {/* right axis: % */}
      {[0, 0.25, 0.5, 0.75, 1].map((v) => (
        <text key={`p${v}`} x={W - m.r + 5} y={yPct(v) + 3} fontSize={8} textAnchor="start" fill="#c0392b">{(v * 100).toFixed(0)}%</text>
      ))}
      {xticks.map((d) => (
        <text key={`x${d}`} x={xf(d)} y={H - m.b + 12} fontSize={8} textAnchor="middle" fill="#555">{num(d)}</text>
      ))}
      <text x={W / 2} y={H - 2} fontSize={8.5} textAnchor="middle" fill="#333" fontWeight={700}>DEPTH (ft)</text>
      <text x={12} y={m.t + 2} fontSize={8} fill="#21a06a" fontWeight={700}>ROP ft/hr</text>
      <text x={W - 40} y={m.t + 2} fontSize={8} fill="#c0392b" fontWeight={700}>Risk / Oil</text>

      <polyline points={line((s) => s.rop, yRop)} fill="none" stroke="#21a06a" strokeWidth={1.8} />
      <polyline points={line((s) => s.risk, yPct)} fill="none" stroke="#c0392b" strokeWidth={1.8} />
      <polyline points={line((s) => Math.min(1, s.oil_index * 4), yPct)} fill="none" stroke="#2a6fb0" strokeWidth={1.6} strokeDasharray="4 2" />
      <g fontSize={8}>
        <rect x={m.l + 6} y={m.t} width={9} height={3} fill="#21a06a" /><text x={m.l + 18} y={m.t + 3} fill="#444">ROP</text>
        <rect x={m.l + 54} y={m.t} width={9} height={3} fill="#c0392b" /><text x={m.l + 66} y={m.t + 3} fill="#444">Failure risk</text>
        <rect x={m.l + 140} y={m.t} width={9} height={3} fill="#2a6fb0" /><text x={m.l + 152} y={m.t + 3} fill="#444">Oil index (×4)</text>
      </g>
    </svg>
  );
}

// ---------- KPI band ----------

function Kpi({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="pr-kpi">
      <div className="pr-kpi-l">{label}</div>
      <div className="pr-kpi-v">{value}</div>
      {sub && <div className="pr-kpi-s">{sub}</div>}
    </div>
  );
}

// ---------- main ----------

export function PrintReport({ snap, campos }: { snap: Snapshot | null; campos: CamposData | null }) {
  const sim = campos?.simulation;
  const sum = sim?.summary;
  const best: CamposFormation | undefined = campos?.formations.find((f) => f.formation_name === sum?.best_zone);
  const now = new Date();
  const dataset = campos?.dataset ?? "Live telemetry";
  const docId = `YKN-DT-${now.toISOString().slice(0, 10).replace(/-/g, "")}`;

  return (
    <div className="print-report">
      {/* LaTeX \maketitle-style title block */}
      <div className="pr-title-block">
        <div className="pr-rule" />
        <h1>YANKCO Geoscientific Simulation Report</h1>
        <div className="pr-authorline">Digital Twin Engineering · Formation Evaluation &amp; Drilling Forecast</div>
        <div className="pr-dateline">{now.toLocaleDateString(undefined, { year: "numeric", month: "long", day: "numeric" })}</div>
        <div className="pr-rule" />
        <div className="pr-abstract">
          <b>Abstract.</b> This report presents a depth-registered geoscientific evaluation of the
          {" "}<i>{dataset}</i> dataset — lithostratigraphy, petrophysical properties, fluid saturations and a
          modelled drilling-performance forecast — alongside the live digital-twin packer integrity state.
          Document reference <span className="pr-mono">{docId}</span>.
        </div>
      </div>

      {/* 1. Executive summary */}
      <section>
        <h2>1 · Executive Summary</h2>
        {sum ? (
          <div className="pr-kpis">
            <Kpi label="Target depth" value={`${num(sum.target_depth)} ft`} />
            <Kpi label="Formations" value={`${campos!.formations.length}`} sub={`${sim!.samples.length} samples`} />
            <Kpi label="Best reservoir" value={sum.best_zone} sub={`${num(sum.best_zone_depth[0])}–${num(sum.best_zone_depth[1])} ft`} />
            <Kpi label="Reservoir quality" value={best ? `${num(best.reservoir_quality, 1)}/100` : "—"} />
            <Kpi label="Cum. oil index" value={num(sum.oil_index, 1)} />
            <Kpi label="Max failure risk" value={`${(sum.max_risk * 100).toFixed(0)}%`} />
            <Kpi label="Est. drill time" value={`${num(sum.estimated_time_hr, 1)} hr`} />
            <Kpi label="Curve source" value={campos!.drilling_rows > 0 ? "Drilling CSV" : "Formation model"} sub={`${campos!.drilling_rows} rows`} />
          </div>
        ) : (
          <p>No CSV / formation dataset loaded — this report covers live packer telemetry only. Load a dataset in the YANKCO Drilling view for full geoscientific analysis.</p>
        )}
      </section>

      {/* 2. Well integrity */}
      <section>
        <h2>2 · Well Integrity &amp; Live Packer State</h2>
        {snap ? (
          <table>
            <tbody>
              <tr><th>Phase</th><td>{snap.phase}</td><th>Packer spec</th><td>{snap.spec.id_key}</td></tr>
              <tr><th>Tubing pressure</th><td>{num(snap.downhole.tubing_pressure_psi)} psi</td><th>Annulus pressure</th><td>{num(snap.downhole.annulus_pressure_psi)} psi</td></tr>
              <tr><th>Differential</th><td>{num(snap.downhole.differential_psi)} psi</td><th>Pressure utilization</th><td>{(snap.packer.pressure_utilization * 100).toFixed(0)}%</td></tr>
              <tr><th>Seal margin</th><td>{num(snap.packer.seal_margin_psi)} psi</td><th>Hold margin</th><td>{num(snap.packer.hold_margin_lbf)} lbf</td></tr>
              <tr><th>BHT</th><td>{num(snap.downhole.bht_f)} °F</td><th>TVD</th><td>{num(snap.downhole.tvd_ft)} ft</td></tr>
              <tr><th>Max working pressure</th><td>{num(snap.spec.max_working_pressure_psi)} psi</td><th>Tensile rating</th><td>{num(snap.spec.tensile_rating_lb)} lb</td></tr>
            </tbody>
          </table>
        ) : <p>No live snapshot available.</p>}
      </section>

      {/* 3. Composite log */}
      {campos && sim && (
        <section className="pr-break">
          <h2>3 · Composite Well Log</h2>
          <p className="pr-cap">Depth-registered lithology, porosity/permeability, fluid saturations and pressure/temperature. ★ / red outline marks the primary reservoir target.</p>
          <CompositeLog data={campos} />
        </section>
      )}

      {/* 4. Formation evaluation table */}
      {campos && campos.formations.length > 0 && (
        <section className="pr-break">
          <h2>4 · Formation Evaluation</h2>
          <table className="pr-data">
            <thead>
              <tr>
                <th>Formation</th><th>Type</th><th>Top (ft)</th><th>Base (ft)</th><th>Thick (ft)</th>
                <th>φ (%)</th><th>k (mD)</th><th>P grad</th><th>T grad</th><th>So</th><th>Sw</th><th>Sg</th><th>RQ</th>
              </tr>
            </thead>
            <tbody>
              {[...campos.formations].sort((a, b) => a.depth_start - b.depth_start).map((f, i) => (
                <tr key={i} className={f.formation_name === sum?.best_zone ? "pr-best" : ""}>
                  <td style={{ borderLeft: `4px solid ${lithoColor(f.formation_name, f.formation_type)}` }}>{f.formation_name}</td>
                  <td>{f.formation_type || "—"}</td>
                  <td>{num(f.depth_start)}</td><td>{num(f.depth_end)}</td><td>{num(f.thickness)}</td>
                  <td>{(f.porosity * 100).toFixed(1)}</td><td>{num(f.permeability, 1)}</td>
                  <td>{f.pressure_gradient.toFixed(3)}</td><td>{f.temperature_gradient.toFixed(3)}</td>
                  <td>{(f.oil_saturation * 100).toFixed(0)}</td><td>{(f.water_saturation * 100).toFixed(0)}</td><td>{(f.gas_saturation * 100).toFixed(0)}</td>
                  <td>{num(f.reservoir_quality, 1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="pr-cap">φ porosity · k permeability · P/T gradients in psi/ft and °F/ft · So/Sw/Sg oil/water/gas saturation · RQ reservoir quality (0–100).</p>
        </section>
      )}

      {/* 5. Drilling performance */}
      {sim && sim.samples.length > 1 && (
        <section className="pr-break">
          <h2>5 · Drilling Performance Forecast</h2>
          <p className="pr-cap">Modelled rate of penetration, cumulative failure risk and normalized oil index across the planned section.</p>
          <DepthChart samples={sim.samples} />
        </section>
      )}

      {/* 6. Assessment */}
      {sum && best && (
        <section>
          <h2>6 · Reservoir Assessment &amp; Recommendation</h2>
          <p>
            The primary target is <b>{sum.best_zone}</b> ({num(sum.best_zone_depth[0])}–{num(sum.best_zone_depth[1])} ft,
            {" "}{num(best.thickness)} ft gross), carrying the highest reservoir-quality index ({num(best.reservoir_quality, 1)}/100)
            with {(best.porosity * 100).toFixed(1)}% porosity, {num(best.permeability, 1)} mD permeability and
            {" "}{(best.oil_saturation * 100).toFixed(0)}% oil saturation.
            Cumulative oil index across the column is {num(sum.oil_index, 1)}; peak modelled failure risk is
            {" "}{(sum.max_risk * 100).toFixed(0)}%{sum.max_risk > 0.5 ? " — elevated; verify pressure management and packer seal margin before setting." : " — within nominal range."}
            {" "}Estimated section drilling time is {num(sum.estimated_time_hr, 1)} hr.
          </p>
        </section>
      )}

      <section>
        <h2>Engineering Note</h2>
        <p className="pr-note">Generated by the YANKCO portfolio Digital Twin. Telemetry and formation curves are simulated / user-loaded for engineering demonstration; values are not from a producing well and must not be used for operational decisions.</p>
      </section>

      <section>
        <h2>References &amp; Attribution</h2>
        <ol className="pr-refs">
          <li>Halliburton. <i>Using Artificial Intelligence to Redevelop a Declining Brownfield</i> — Petronas Dulang field, LOGIX autonomous steering. Public case study H014371.</li>
          <li>Halliburton. <i>Autonomous Drilling — Colombia AI benchmark case</i> (reported 33% ROP increase; 15–45% casing/liner running-speed improvement). Public case study.</li>
          <li>Halliburton. <i>RTTS Packer</i> product datasheet, ref. H08344. Used to parametrize the simulated packer envelope.</li>
        </ol>
        <p className="pr-note">
          LOGIX™, iCruise™, Geo-Span™ and Halliburton® are trademarks of Halliburton Energy Services, Inc.,
          referenced nominatively as an engineering benchmark. Any performance figures attributed to these case
          studies are Halliburton's published results, not YANKCO results. YANKCO is an independent, non-commercial
          portfolio project — not affiliated with, sponsored by, or endorsed by Halliburton — and
          reproduces no Halliburton proprietary source code, software, algorithm or confidential data.
        </p>
      </section>
    </div>
  );
}
