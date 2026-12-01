import { useEffect, useState } from "react";
import { Plot } from "./Plot";

/** PHOENIX INVERSION ENGINE — Bayesian seismic inversion tab
 *  (Buland & Omre, 2003). Consumes /api/phoenix/* and visualizes with Plotly. */

const FG = "#d6e0ea", DIM = "#7c8b9c", GRID = "#1a2029";

const layout = (title: string, extra: any = {}) => ({
  title: { text: title, font: { color: DIM, size: 12 } },
  paper_bgcolor: "transparent",
  plot_bgcolor: "transparent",
  font: { color: FG, size: 10, family: "SF Mono, ui-monospace, monospace" },
  margin: { l: 55, r: 12, t: 30, b: 34 },
  xaxis: { gridcolor: GRID, zerolinecolor: GRID },
  yaxis: { gridcolor: GRID, zerolinecolor: GRID },
  showlegend: true,
  legend: { orientation: "h", y: -0.22, font: { size: 9 } },
  ...extra,
});

async function post(path: string, body: unknown) {
  const r = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
}

export function PhoenixInversion() {
  const [info, setInfo] = useState<any>(null);
  const [ac, setAc] = useState<any>(null);
  const [el, setEl] = useState<any>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [noise, setNoise] = useState(0.05);
  const [freq, setFreq] = useState(25);
  const [seed, setSeed] = useState(42);

  useEffect(() => {
    fetch("/api/phoenix/info").then((r) => r.json()).then(setInfo).catch(() => {});
  }, []);

  const runAcoustic = async () => {
    setBusy("acoustic"); setError(null);
    try {
      setAc(await post("/api/phoenix/acoustic", { noise, wavelet_freq: freq, seed }));
    } catch (e: any) { setError(String(e)); }
    setBusy(null);
  };

  const runElastic = async () => {
    setBusy("elastic"); setError(null);
    try {
      setEl(await post("/api/phoenix/elastic", { noise, wavelet_freq: freq, seed }));
    } catch (e: any) { setError(String(e)); }
    setBusy(null);
  };

  const q = ac?.quality, eq = el?.quality;
  const src = ac?.earth_source ?? el?.earth_source;
  const srcLabel = src
    ? (src.earth_source === "loaded_dataset" ? `earth: loaded CSV · ${src.n_layers} layers`
      : src.earth_source === "campos_default" ? `earth: Campos default · ${src.n_layers} layers`
      : "earth: synthetic seed")
    : null;

  return (
    <div className="phoenix">
      <div className="panel">
        <div className="head">
          <span>PHOENIX INVERSION ENGINE · Bayesian Linearized Inversion (Buland &amp; Omre, 2003)</span>
          {info && (
            <span className="mono" style={{ color: "var(--accent-2)" }}>
              device: {info.device}{info.has_torch ? " · torch" : " · numpy"}
            </span>
          )}
          {srcLabel && (
            <span className="mono" style={{ color: src.earth_source === "loaded_dataset" ? "var(--ok)" : "var(--text-dim)", marginLeft: 10 }}>
              · {srcLabel}
            </span>
          )}
        </div>
        <div className="body phx-controls">
          <label>Noise <b className="mono">{(noise * 100).toFixed(0)}%</b>
            <input type="range" min={0} max={0.3} step={0.01} value={noise}
              onChange={(e) => setNoise(+e.target.value)} />
          </label>
          <label>Wavelet Ricker <b className="mono">{freq} Hz</b>
            <input type="range" min={10} max={60} step={1} value={freq}
              onChange={(e) => setFreq(+e.target.value)} />
          </label>
          <label>Seed <b className="mono">{seed}</b>
            <input type="range" min={1} max={99} step={1} value={seed}
              onChange={(e) => setSeed(+e.target.value)} />
          </label>
          <button className="btn accent" onClick={runAcoustic} disabled={!!busy}>
            {busy === "acoustic" ? "Inverting…" : "▶ Acoustic Inversion"}
          </button>
          <button className="btn accent" onClick={runElastic} disabled={!!busy}>
            {busy === "elastic" ? "Inverting…" : "▶ Elastic Inversion (AVO) + Facies"}
          </button>
          {error && <span style={{ color: "var(--crit)", fontSize: 11 }}>{error}</span>}
        </div>
      </div>

      {ac && (
        <div className="phx-row">
          <div className="panel phx-plot">
            <div className="head">
              <span>Acoustic Impedance — Bayesian posterior</span>
              <span className="mono" style={{ color: "var(--ok)" }}>
                r = {q.correlation.toFixed(3)} · {(q.time * 1000).toFixed(0)} ms · {q.device}
              </span>
            </div>
            <div className="body" style={{ height: 320 }}>
              <Plot
                data={[
                  { x: ac.t, y: ac.impedance_p90, line: { width: 0 }, showlegend: false, hoverinfo: "skip" },
                  { x: ac.t, y: ac.impedance_p10, fill: "tonexty", fillcolor: "rgba(42,157,244,0.15)", line: { width: 0 }, name: "P10–P90" },
                  { x: ac.t, y: ac.impedance_true, name: "Truth", line: { color: "#7c8b9c", width: 1.5, dash: "dot" } },
                  { x: ac.t, y: ac.low_freq_model, name: "LF model (well)", line: { color: "#f5a623", width: 1 } },
                  { x: ac.t, y: ac.impedance_inverted, name: "Inverted", line: { color: "#2a9df4", width: 2 } },
                ]}
                layout={layout("ln(Z) posterior · mean and P10–P90 uncertainty", {
                  xaxis: { title: "t (s)", gridcolor: GRID },
                  yaxis: { title: "Z (m/s·g/cc)", gridcolor: GRID },
                })}
              />
            </div>
          </div>
          <div className="panel phx-plot">
            <div className="head"><span>Observed seismic × posterior synthetic</span>
              <span className="mono">rms residual {q.residual_rms.toFixed(4)}</span>
            </div>
            <div className="body" style={{ height: 320 }}>
              <Plot
                data={[
                  { x: ac.t, y: ac.seismic, name: "Observed", line: { color: "#7c8b9c", width: 1 } },
                  { x: ac.t, y: ac.synthetic, name: "Synthetic", line: { color: "#e8442a", width: 1.5 } },
                ]}
                layout={layout("data fit", { xaxis: { title: "t (s)", gridcolor: GRID } })}
              />
            </div>
          </div>
        </div>
      )}

      {el && (
        <>
          <div className="phx-row">
            {(["Vp", "Vs", "rho"] as const).map((p) => (
              <div key={p} className="panel phx-plot">
                <div className="head">
                  <span>{p === "rho" ? "Density ρ" : p}</span>
                  <span className="mono" style={{ color: "var(--ok)" }}>
                    r = {eq.correlations[p].toFixed(3)}
                  </span>
                </div>
                <div className="body" style={{ height: 260 }}>
                  <Plot
                    data={[
                      { x: el.t, y: el[`${p}_true`], name: "Truth", line: { color: "#7c8b9c", width: 1.5, dash: "dot" } },
                      { x: el.t, y: el[p], name: "Inverted", line: { color: "#2a9df4", width: 2 } },
                    ]}
                    layout={layout(p === "rho" ? "g/cc" : "m/s", {
                      xaxis: { title: "t (s)", gridcolor: GRID },
                    })}
                  />
                </div>
              </div>
            ))}
          </div>

          {el.facies && (
            <div className="phx-row">
              <div className="panel phx-plot">
                <div className="head">
                  <span>Bayesian Facies Classification</span>
                  <span className="mono" style={{ color: "var(--ok)" }}>
                    accuracy {(el.facies.accuracy * 100).toFixed(1)}%
                  </span>
                </div>
                <div className="body" style={{ height: 260 }}>
                  <Plot
                    data={[
                      { x: el.t, y: el.facies.true_idx, name: "Truth", mode: "lines", line: { color: "#7c8b9c", width: 1, shape: "hv", dash: "dot" } },
                      { x: el.t, y: el.facies.predicted_idx, name: "Predicted", mode: "lines", line: { color: "#21c07a", width: 2, shape: "hv" } },
                    ]}
                    layout={layout("facies per sample", {
                      xaxis: { title: "t (s)", gridcolor: GRID },
                      yaxis: {
                        gridcolor: GRID, tickmode: "array",
                        tickvals: el.facies.names.map((_: string, i: number) => i),
                        ticktext: el.facies.names,
                      },
                    })}
                  />
                </div>
              </div>
              <div className="panel phx-plot">
                <div className="head"><span>Posterior facies probabilities</span></div>
                <div className="body" style={{ height: 260 }}>
                  <Plot
                    data={[{
                      z: (el.facies.posterior as number[][])[0].map((_: number, j: number) =>
                        (el.facies.posterior as number[][]).map((row) => row[j])),
                      x: el.t, y: el.facies.names, type: "heatmap", colorscale: "Viridis",
                      colorbar: { thickness: 8, tickfont: { size: 9, color: FG } },
                    }]}
                    layout={layout("P(facies | Vp, Vs, ρ)", { showlegend: false, xaxis: { title: "t (s)" } })}
                  />
                </div>
              </div>
            </div>
          )}
        </>
      )}

      {!ac && !el && (
        <div className="panel" style={{ padding: 24, color: "var(--text-dim)", fontSize: 13 }}>
          Adjust noise / wavelet / seed and run an inversion. The engine generates a
          layered earth model (sand · shale · limestone · salt), synthesizes the
          seismic with Buland &amp; Omre physics, and recovers the properties with the
          analytical Bayesian posterior — including the P10–P90 uncertainty and the
          facies classification.
        </div>
      )}
    </div>
  );
}
