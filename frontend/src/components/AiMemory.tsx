import { useEffect, useMemo, useState } from "react";
import { CpuChipIcon, Cog6ToothIcon, BookOpenIcon } from "@heroicons/react/24/outline";
import { api } from "../lib/api";
import { loadCamposData, saveCamposData } from "../lib/camposStore";
import { Plot } from "./Plot";
import type { CamposData, CamposGeo, CamposSimulation, MemoryEpisode, MemoryPattern, MemoryRelevant, MemoryStats, TorchTrainResult, TrainResult } from "../lib/types";

/**
 * Operational Episodic Memory — the tab that makes the twin stateful.
 * Every AI Guardian takeover/return, packer set, and pressure test is recorded
 * as an episode (backend/app/agent/episode_memory.py, the AGI3 OraculoML pattern).
 * The Copilot and AI Council retrieve similar past episodes to reason with, and a
 * logistic model (trained on the log + a seed corpus) predicts P(success).
 */
const OUTCOME_CLS: Record<string, string> = {
  SUCCESS: "ok", PARTIAL: "warn", FAILURE: "bad", PENDING: "pend",
};
const OUTCOME_ICON: Record<string, string> = {
  SUCCESS: "✓", PARTIAL: "◐", FAILURE: "✕", PENDING: "⏳",
};

export function AiMemory() {
  const [episodes, setEpisodes] = useState<MemoryEpisode[]>([]);
  const [stats, setStats] = useState<MemoryStats | null>(null);
  const [patterns, setPatterns] = useState<MemoryPattern[]>([]);
  const [relevant, setRelevant] = useState<MemoryRelevant | null>(null);
  const [train, setTrain] = useState<TrainResult | null>(null);
  const [torch, setTorch] = useState<TorchTrainResult | null>(null);
  const [torchBusy, setTorchBusy] = useState(false);
  const [campos, setCampos] = useState<CamposData | null>(null);
  const [sim, setSim] = useState<CamposSimulation | null>(null);
  const [geo, setGeo] = useState<CamposGeo | null>(null);
  const [formationFile, setFormationFile] = useState<File | null>(null);
  const [episodesFile, setEpisodesFile] = useState<File | null>(null);
  const [drillingFile, setDrillingFile] = useState<File | null>(null);
  const [uploadMsg, setUploadMsg] = useState("Select formation, episodes and drilling CSVs, then load. Empty drilling CSV is accepted but will fall back to the formation model.");
  const [busy, setBusy] = useState(false);
  const [dataBusy, setDataBusy] = useState("");

  const load = async () => {
    try {
      const [e, s, r] = await Promise.all([api.memoryEpisodes(30), api.memoryStats(), api.memoryRelevant()]);
      setEpisodes(e.episodes);
      setStats(e.stats);
      setPatterns(s.patterns.patterns);
      setRelevant(r);
    } catch { /* ignore */ }
  };

  useEffect(() => {
    const cached = loadCamposData();
    if (cached) {
      setCampos(cached);
      setSim(cached.simulation);
      setUploadMsg(`CSV dataset already linked: ${cached.formations.length} formation layers, ${cached.drilling_rows} drilling rows. YANKCO Drilling and AI Advisor are reading it too.`);
    }
    // The server persists the last-loaded dataset (until new CSVs are loaded), so
    // it survives refreshes and backend restarts. Adopt it as the source of truth.
    api.camposData().then((d) => {
      if (d?.dataset?.toLowerCase().includes("uploaded")) {
        setCampos(d);
        setSim(d.simulation);
        saveCamposData(d);
        setUploadMsg(`Loaded dataset active on the server: ${d.formations.length} formation layers, ${d.drilling_rows} drilling rows — persists until you load new CSVs.`);
      }
    }).catch(() => { /* ignore — fall back to local cache */ });
    load();
    const id = setInterval(load, 4000);
    return () => clearInterval(id);
  }, []);

  const runTrain = async () => {
    setBusy(true);
    try { setTrain(await api.memoryTrain()); } finally { setBusy(false); }
  };

  const runTorch = async () => {
    setTorchBusy(true);
    try { setTorch(await api.memoryTrainTorch()); } finally { setTorchBusy(false); }
  };

  const readFile = (file: File) =>
    new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result ?? ""));
      reader.onerror = () => reject(reader.error);
      reader.readAsText(file);
    });

  const loadCampos = async () => {
    if (!formationFile) {
      setUploadMsg("Choose the formation CSV first.");
      return;
    }
    setDataBusy("load");
    try {
      const formation_csv = await readFile(formationFile);
      const episodes_csv = episodesFile ? await readFile(episodesFile) : undefined;
      const drilling_csv = drillingFile ? await readFile(drillingFile) : undefined;
      const r = await api.camposLoadCsv({ formation_csv, episodes_csv, drilling_csv });
      setCampos(r.data);
      setSim(r.data.simulation);
      setTrain(r.model);
      setGeo(null);
      saveCamposData(r.data);
      setUploadMsg(`Loaded ${r.data.formations.length} formation layers, ${r.data.drilling_rows} drilling rows, and imported ${r.import.imported} new episodes. Linked to YANKCO Drilling and AI Advisor.`);
      await load();
    } catch {
      setUploadMsg("Could not load the CSV files. Check headers/format.");
    } finally { setDataBusy(""); }
  };

  const simulate = async () => {
    if (!campos?.simulation) {
      setUploadMsg("Load the formation CSV before simulating the future well.");
      return;
    }
    setDataBusy("sim");
    try {
      setSim(campos.simulation);
      setUploadMsg("Future drilling simulation refreshed from the loaded CSV.");
    } finally { setDataBusy(""); }
  };

  const callGeo = async () => {
    setDataBusy("geo");
    try {
      if (formationFile) {
        setGeo(await api.camposGeoCsv({ formation_csv: await readFile(formationFile) }));
        setUploadMsg("Geo relief generated from the selected formation CSV.");
      } else {
        // no file re-selected — use the dataset already loaded on the server
        setGeo(await api.camposGeo());
        setUploadMsg("Geo relief generated from the loaded dataset.");
      }
    } finally { setDataBusy(""); }
  };

  const activeSim = sim ?? campos?.simulation ?? null;

  return (
    <div className="advisor">
      <div className="adv-head">
        <span className="mark">OPERATIONAL MEMORY</span>
        <span className="mono" style={{ color: "var(--accent-2)" }}>
          episodic recall · learns from operational history
        </span>
      </div>

      <div className="mem-top">
        <Stat label="Episodes logged" v={`${stats?.total ?? 0}`} />
        <Stat label="Success rate" v={stats ? `${(stats.success_rate * 100).toFixed(0)}%` : "—"} cls="ok" />
        <Stat label="Avg score" v={stats ? stats.avg_score.toFixed(2) : "—"} />
        <Stat label="Model P(success)" v={relevant?.success_probability == null ? "—" : `${(relevant.success_probability * 100).toFixed(0)}%`} cls="ok" />
        <div className="mem-train">
          <button className="adv-run has-ico" onClick={runTrain} disabled={busy} style={{ marginBottom: 6 }}>
            {busy ? "Training…" : <><Cog6ToothIcon className="hi-btn" aria-hidden="true" />Train success model</>}
          </button>
          <button className="adv-run torch has-ico" onClick={runTorch} disabled={torchBusy} style={{ marginBottom: 6 }}>
            {torchBusy ? "Training (PyTorch)…" : <><CpuChipIcon className="hi-btn" aria-hidden="true" />Train + explore (PyTorch)</>}
          </button>
          {train && (
            <div className={`mem-model ${train.backend === "logistic" ? "ok" : "warn"}`}>
              <b>{train.backend}</b>
              {train.backend === "logistic"
                ? ` · acc ${(train.train_accuracy! * 100).toFixed(0)}% · ${train.n_labelled} samples (${train.n_live ?? 0} live + ${train.n_seed ?? 0} seed)`
                : ` · ${train.reason ?? ""}`}
            </div>
          )}
          {torch && (
            <div className={`mem-model ${torch.backend === "pytorch" ? "torch" : torch.backend === "numpy" ? "ok" : "warn"}`}>
              <b>{torch.backend === "pytorch" ? `PyTorch ${torch.torch_version}` : torch.backend}</b>
              {torch.charts
                ? ` · acc ${(torch.train_accuracy! * 100).toFixed(0)}% · AUC ${torch.auc?.toFixed(2)} · ${torch.n_labelled} samples`
                : ` · ${torch.reason ?? ""}`}
            </div>
          )}
        </div>
      </div>

      <div className="campos-actions">
        <label className="csv-pick">
          <span>Formation CSV</span>
          <input type="file" accept=".csv,text/csv" onChange={(e) => setFormationFile(e.target.files?.[0] ?? null)} />
          <b>{formationFile?.name ?? "not selected"}</b>
        </label>
        <label className="csv-pick">
          <span>Episodes CSV</span>
          <input type="file" accept=".csv,text/csv" onChange={(e) => setEpisodesFile(e.target.files?.[0] ?? null)} />
          <b>{episodesFile?.name ?? "optional"}</b>
        </label>
        <label className="csv-pick">
          <span>Drilling CSV</span>
          <input type="file" accept=".csv,text/csv" onChange={(e) => setDrillingFile(e.target.files?.[0] ?? null)} />
          <b>{drillingFile?.name ?? "optional"}</b>
        </label>
        <button className="adv-run" onClick={loadCampos} disabled={!!dataBusy}>
          {dataBusy === "load" ? "Loading CSV…" : "Load CSV data"}
        </button>
        <button className="adv-run secondary" onClick={simulate} disabled={!!dataBusy}>
          {dataBusy === "sim" ? "Simulating…" : "Simulate future drilling"}
        </button>
        <button className="adv-run geo" onClick={callGeo} disabled={!!dataBusy}>
          {dataBusy === "geo" ? "Calling Geo…" : "Call Geo relief"}
        </button>
      </div>
      <div className="upload-msg">{uploadMsg}</div>

      {activeSim && (
        <div className="campos-grid">
          <div className="mem-panel">
            <div className="adv-h">Campos future-well dataset</div>
            <div className="adv-metrics">
              <Metric label="Formation layers" v={`${activeSim.formations.length}`} />
              <Metric label="Drilling rows" v={`${campos?.drilling_rows ?? 0}`} />
              <Metric label="Target depth" v={`${activeSim.summary.target_depth.toLocaleString()} ft`} />
              <Metric label="Drill time" v={`${activeSim.summary.estimated_time_hr} hr`} />
              <Metric label="Max risk" v={`${(activeSim.summary.max_risk * 100).toFixed(0)}%`} cls={activeSim.summary.max_risk > 0.6 ? "warn" : "ok"} />
              <Metric label="Oil index" v={`${activeSim.summary.oil_index}`} cls="ok" />
              <Metric label="Best zone" v={activeSim.summary.best_zone} />
              <Metric label="Curve source" v={activeSim.summary.source === "uploaded_drilling_csv" ? "drilling CSV" : "formation model"} />
            </div>
            <div className="formation-table">
              {activeSim.formations.map((f) => (
                <div key={`${f.formation_name}-${f.depth_start}`}>
                  <b>{f.formation_name}</b>
                  <span>{f.depth_start.toFixed(0)}-{f.depth_end.toFixed(0)} ft</span>
                  <span>phi {(f.porosity * 100).toFixed(0)}%</span>
                  <span>perm {f.permeability}</span>
                  <span>Qo {f.reservoir_quality}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="mem-panel">
            <div className="adv-h">Future drilling response by depth</div>
            <div className="campos-plot">
              <Plot
                data={[
                  { x: activeSim.samples.map((s) => s.depth), y: activeSim.samples.map((s) => s.rop), name: "ROP ft/hr", line: { color: "#21c07a", width: 2 } },
                  { x: activeSim.samples.map((s) => s.depth), y: activeSim.samples.map((s) => s.risk * 100), name: "Risk %", yaxis: "y2", line: { color: "#e8442a", width: 2 } },
                  { x: activeSim.samples.map((s) => s.depth), y: activeSim.samples.map((s) => s.oil_index * 100), name: "Oil index", yaxis: "y2", line: { color: "#2a9df4", width: 2, dash: "dot" } },
                ] as any}
                layout={{
                  margin: { l: 44, r: 46, t: 8, b: 34 },
                  paper_bgcolor: "transparent",
                  plot_bgcolor: "transparent",
                  legend: { orientation: "h", y: 1.15, font: { size: 9, color: "#7c8b9c" } },
                  xaxis: { title: { text: "depth (ft)", font: { size: 9, color: "#7c8b9c" } }, gridcolor: "#1a2029", color: "#7c8b9c" },
                  yaxis: { title: { text: "ROP", font: { size: 9, color: "#7c8b9c" } }, gridcolor: "#1a2029", color: "#7c8b9c" },
                  yaxis2: { title: { text: "risk / index", font: { size: 9, color: "#7c8b9c" } }, overlaying: "y", side: "right", gridcolor: "#1a2029", color: "#7c8b9c", range: [0, 100] },
                }}
              />
            </div>
          </div>
        </div>
      )}

      {geo && (
        <div className="campos-grid geo-grid">
          <div className="mem-panel">
            <div className="adv-h">Geo relief · Campos structural surface</div>
            <div className="geo-plot">
              <Plot
                data={[
                  {
                    type: "surface",
                    x: geo.surface.x,
                    y: geo.surface.y,
                    z: geo.surface.z,
                    colorscale: "Viridis",
                    showscale: false,
                    contours: { z: { show: true, usecolormap: true, highlightcolor: "#fff", project: { z: true } } },
                  },
                  ...(geo.target ? [
                    { // stem rising from the crest
                      type: "scatter3d", mode: "lines",
                      x: [geo.target.x, geo.target.x], y: [geo.target.y, geo.target.y],
                      z: [geo.target.relief_m, geo.target.relief_m + 60],
                      line: { color: "#e8442a", width: 5 }, hoverinfo: "skip", showlegend: false,
                    },
                    { // target marker + label
                      type: "scatter3d", mode: "markers+text",
                      x: [geo.target.x], y: [geo.target.y], z: [geo.target.relief_m + 64],
                      marker: { size: 6, color: "#e8442a", symbol: "diamond", line: { color: "#fff", width: 1 } },
                      text: ["▼ SEAL TARGET"], textposition: "top center",
                      textfont: { color: "#ff8a80", size: 11 },
                      hovertext: [`Seal target · ${geo.target.zone} · ${geo.target.depth_ft[0]}–${geo.target.depth_ft[1]} ft · RQ ${geo.target.reservoir_quality}/100`],
                      hoverinfo: "text", showlegend: false,
                    },
                  ] : []),
                ] as any}
                layout={{
                  margin: { l: 0, r: 0, t: 0, b: 0 },
                  paper_bgcolor: "transparent",
                  plot_bgcolor: "transparent",
                  scene: {
                    aspectmode: "manual",
                    aspectratio: { x: 1.9, y: 1.9, z: 0.55 },
                    xaxis: { title: "E-W km", color: "#7c8b9c", gridcolor: "#1a2029" },
                    yaxis: { title: "N-S km", color: "#7c8b9c", gridcolor: "#1a2029" },
                    zaxis: { title: "relief m", color: "#7c8b9c", gridcolor: "#1a2029" },
                    camera: { eye: { x: 1.5, y: 1.5, z: 0.55 } },
                  },
                }}
              />
            </div>
          </div>
          <div className="mem-panel">
            <div className="adv-h">Geo interpretation</div>
            {geo.target && (
              <div className="geo-target">
                <span className="gt-dot" />
                <b>Seal target</b> · {geo.target.zone} · {geo.target.depth_ft[0].toFixed(0)}–{geo.target.depth_ft[1].toFixed(0)} ft
                · crest {geo.target.relief_m.toFixed(0)} m · RQ {geo.target.reservoir_quality.toFixed(0)}/100
              </div>
            )}
            <div className="mem-note">{geo.recommendation}</div>
            <div className="formation-table">
              {geo.horizons.map((h) => (
                <div key={`${h.name}-${h.top}`} className={geo.target && h.name === geo.target.zone && h.top === geo.target.depth_ft[0] ? "gt-row" : ""}>
                  <b>{h.name}</b>
                  <span>{h.top.toFixed(0)}-{h.base.toFixed(0)} ft</span>
                  <span>quality {h.quality}</span>
                  <span>oil {(h.oil_saturation * 100).toFixed(0)}%</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {relevant && (
        <div className="mem-reco">
          <span className="mw-title">Live memory recommendation</span>
          <span>{relevant.recommendation}</span>
        </div>
      )}

      {torch?.charts && <TorchPanel t={torch} />}

      {train?.weights && (
        <div className="mem-weights">
          <span className="mw-title">Learned P(success) weights:</span>
          {Object.entries(train.weights).map(([k, v]) => (
            <span key={k} className={`mw-chip ${v < 0 ? "neg" : "pos"}`}>{k}: {v.toFixed(2)}</span>
          ))}
          <span className="mw-note">negative = raises failure risk (near-envelope pressure ↓ success)</span>
        </div>
      )}

      <div className="mem-grid">
        <div className="mem-panel">
          <div className="adv-h">Episode log</div>
          {episodes.length === 0 && (
            <div className="adv-empty">
              No episodes yet. Run the workflow (or ▶ DEMO): setting the packer, a pressure test, or
              tripping the AI Guardian each writes an episode the Copilot &amp; Council can recall.
            </div>
          )}
          {episodes.map((e) => (
            <div key={e.id} className={`mem-ep ${OUTCOME_CLS[e.outcome]}`}>
              <div className="me-top">
                <span className="me-type">{e.type}</span>
                <span className={`me-out ${OUTCOME_CLS[e.outcome]}`}>{OUTCOME_ICON[e.outcome]} {e.outcome}</span>
              </div>
              <div className="me-meta">
                <span>{e.util_pct.toFixed(0)}% MWP</span>
                <span>Δ {e.differential_psi.toFixed(0)} psi</span>
                <span>{e.agent}</span>
                <span className="me-t">t={e.t.toFixed(0)}s</span>
              </div>
              {e.reason && <div className="me-reason">{e.reason}</div>}
            </div>
          ))}
        </div>

        <div className="mem-panel">
          <div className="adv-h">Success patterns (mean winning conditions)</div>
          {patterns.length === 0 && <div className="adv-empty">Patterns emerge as successful episodes accumulate.</div>}
          {patterns.map((p) => (
            <div key={p.name} className="mem-pat">
              <div className="mp-top"><span>{p.name}</span><b>×{p.count}</b></div>
              <div className="mp-meta">
                <span>Δ {p.avg_differential_psi.toLocaleString()} psi</span>
                <span>{p.avg_util_pct.toFixed(0)}% MWP</span>
                <span>{p.avg_axial_lbf.toLocaleString()} lbf</span>
              </div>
            </div>
          ))}
          <div className="mem-note has-ico">
            <BookOpenIcon className="hi-note" aria-hidden="true" /> The Copilot and AI Council read this memory before advising — similar past episodes and the
            learned success probability are injected into their reasoning.
          </div>
        </div>
      </div>
    </div>
  );
}

function Stat({ label, v, cls }: { label: string; v: string; cls?: string }) {
  return <div className={`mem-stat ${cls || ""}`}><div className="l">{label}</div><div className="v">{v}</div></div>;
}

function Metric({ label, v, cls }: { label: string; v: string; cls?: string }) {
  return <div className={`adv-metric ${cls || ""}`}><div className="l">{label}</div><div className="v">{v}</div></div>;
}

/* ----- PyTorch exploration panel ----- */
const FEAT_LABEL: Record<string, string> = {
  differential_psi: "Δp (psi)",
  util_pct: "Util %MWP",
  axial_lbf: "Axial (lbf)",
  temp_f: "Temp °F",
};
const OK = "#21c07a", BAD = "#e8442a", BLUE = "#2a9df4", GREY = "#7c8b9c", GRID = "#1a2029";
const flabel = (f: string) => FEAT_LABEL[f] ?? f;
const axis = (title: string, extra: Record<string, unknown> = {}) => ({
  title: { text: title, font: { size: 9, color: GREY } },
  gridcolor: GRID, zerolinecolor: GRID, color: GREY, ...extra,
});
const baseLayout = (extra: Record<string, unknown> = {}) => ({
  margin: { l: 50, r: 18, t: 12, b: 40 },
  paper_bgcolor: "transparent", plot_bgcolor: "transparent",
  font: { color: GREY, size: 10 },
  legend: { orientation: "h", y: 1.2, x: 0, font: { size: 9, color: GREY } },
  ...extra,
});

function TorchPanel({ t }: { t: TorchTrainResult }) {
  const c = t.charts!;
  const feats = c.features;
  const [xf, setXf] = useState(feats[1] ?? feats[0]); // default util_pct
  const [yf, setYf] = useState(feats[0]);             // default differential
  const [hf, setHf] = useState(feats[1] ?? feats[0]);

  const succ = useMemo(() => c.scatter.filter((p) => p.outcome === "SUCCESS"), [c.scatter]);
  const fail = useMemo(() => c.scatter.filter((p) => p.outcome === "FAILURE"), [c.scatter]);
  const isTorch = t.backend === "pytorch";

  return (
    <div className="torch-section">
      <div className="torch-head">
        <span className="mark has-ico"><CpuChipIcon className="hi-mark" aria-hidden="true" />PYTORCH EXPLORATION ENGINE</span>
        <span className="torch-sub">
          {isTorch ? `torch ${t.torch_version} · nn.Linear · Adam · BCE loss` : `${t.backend} fallback (torch not installed)`}
          {" · "}{t.n_labelled} labelled ({t.n_live} live + {t.n_seed} seed) · {t.epochs} epochs
        </span>
        <div className="torch-kpis">
          <span className="tk"><i>Accuracy</i><b>{((t.train_accuracy ?? 0) * 100).toFixed(1)}%</b></span>
          <span className="tk"><i>ROC AUC</i><b>{t.auc?.toFixed(3)}</b></span>
          <span className="tk"><i>Log loss</i><b>{t.log_loss?.toFixed(3)}</b></span>
          <span className={`tk badge ${isTorch ? "on" : "off"}`}><i>Engine</i><b>{isTorch ? "PyTorch" : t.backend}</b></span>
        </div>
      </div>

      <div className="torch-grid">
        {/* Training curve */}
        <div className="torch-card">
          <div className="tc-title">Training curve — autograd descent</div>
          <div className="tc-plot">
            <Plot
              data={[
                { x: c.history.map((h) => h.epoch), y: c.history.map((h) => h.loss), name: "BCE loss", line: { color: BLUE, width: 2 } },
                { x: c.history.map((h) => h.epoch), y: c.history.map((h) => h.acc), name: "Accuracy", yaxis: "y2", line: { color: OK, width: 2 } },
              ] as any}
              layout={baseLayout({
                xaxis: axis("epoch"),
                yaxis: axis("BCE loss"),
                yaxis2: { ...axis("accuracy"), overlaying: "y", side: "right", range: [0, 1] },
              })}
            />
          </div>
        </div>

        {/* Feature importance */}
        <div className="torch-card">
          <div className="tc-title">Permutation importance — Δ log-loss when shuffled</div>
          <div className="tc-plot">
            <Plot
              data={[{
                type: "bar", orientation: "h",
                x: feats.map((f) => c.importance[f]),
                y: feats.map(flabel),
                marker: { color: feats.map((f) => (c.importance[f] >= 0 ? BLUE : GREY)) },
                text: feats.map((f) => c.importance[f].toFixed(3)), textposition: "auto",
              }] as any}
              layout={baseLayout({ margin: { l: 78, r: 18, t: 12, b: 40 }, showlegend: false, xaxis: axis("importance (higher = model relies more)"), yaxis: axis("") })}
            />
          </div>
        </div>

        {/* ROC curve */}
        <div className="torch-card">
          <div className="tc-title">ROC curve — AUC {c.roc.auc.toFixed(3)}</div>
          <div className="tc-plot">
            <Plot
              data={[
                { x: c.roc.fpr, y: c.roc.tpr, name: "model", line: { color: OK, width: 2 }, fill: "tozeroy", fillcolor: "rgba(33,192,122,.10)" },
                { x: [0, 1], y: [0, 1], name: "chance", line: { color: GREY, width: 1, dash: "dash" } },
              ] as any}
              layout={baseLayout({ xaxis: axis("false positive rate", { range: [0, 1] }), yaxis: axis("true positive rate", { range: [0, 1] }) })}
            />
          </div>
        </div>

        {/* Confusion matrix */}
        <div className="torch-card">
          <div className="tc-title">Confusion matrix @ 0.5</div>
          <div className="confusion">
            <div className="cm-corner" />
            <div className="cm-hdr">pred SUCCESS</div>
            <div className="cm-hdr">pred FAILURE</div>
            <div className="cm-side">true SUCCESS</div>
            <div className="cm-cell tp">{c.confusion.tp}<i>TP</i></div>
            <div className="cm-cell fn">{c.confusion.fn}<i>FN</i></div>
            <div className="cm-side">true FAILURE</div>
            <div className="cm-cell fp">{c.confusion.fp}<i>FP</i></div>
            <div className="cm-cell tn">{c.confusion.tn}<i>TN</i></div>
          </div>
          <div className="cm-note">
            precision {(c.confusion.tp / Math.max(1, c.confusion.tp + c.confusion.fp)).toFixed(2)} ·
            recall {(c.confusion.tp / Math.max(1, c.confusion.tp + c.confusion.fn)).toFixed(2)}
          </div>
        </div>

        {/* Distribution explorer */}
        <div className="torch-card">
          <div className="tc-title">
            Distribution — success vs failure
            <select value={hf} onChange={(e) => setHf(e.target.value)} className="torch-sel">
              {feats.map((f) => <option key={f} value={f}>{flabel(f)}</option>)}
            </select>
          </div>
          <div className="tc-plot">
            <Plot
              data={[
                { type: "histogram", x: c.distributions[hf].success, name: "SUCCESS", marker: { color: "rgba(33,192,122,.55)" }, nbinsx: 18 },
                { type: "histogram", x: c.distributions[hf].failure, name: "FAILURE", marker: { color: "rgba(232,68,42,.55)" }, nbinsx: 18 },
              ] as any}
              layout={baseLayout({ barmode: "overlay", xaxis: axis(flabel(hf)), yaxis: axis("count") })}
            />
          </div>
        </div>

        {/* Cross-plot explorer */}
        <div className="torch-card">
          <div className="tc-title">
            Cross-plot
            <select value={xf} onChange={(e) => setXf(e.target.value)} className="torch-sel">
              {feats.map((f) => <option key={f} value={f}>x: {flabel(f)}</option>)}
            </select>
            <select value={yf} onChange={(e) => setYf(e.target.value)} className="torch-sel">
              {feats.map((f) => <option key={f} value={f}>y: {flabel(f)}</option>)}
            </select>
          </div>
          <div className="tc-plot">
            <Plot
              data={[
                { type: "scatter", mode: "markers", name: "SUCCESS", x: succ.map((p) => (p as any)[xf]), y: succ.map((p) => (p as any)[yf]), marker: { color: OK, size: 7, opacity: 0.75, line: { color: "#0a0e14", width: 0.5 } } },
                { type: "scatter", mode: "markers", name: "FAILURE", x: fail.map((p) => (p as any)[xf]), y: fail.map((p) => (p as any)[yf]), marker: { color: BAD, size: 8, opacity: 0.85, symbol: "x" } },
              ] as any}
              layout={baseLayout({ xaxis: axis(flabel(xf)), yaxis: axis(flabel(yf)) })}
            />
          </div>
        </div>
      </div>
    </div>
  );
}
