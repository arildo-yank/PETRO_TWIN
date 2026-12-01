import { useEffect, useMemo, useState } from "react";
import { SiteNav } from "./SiteNav";
import { Plot } from "./Plot";
import { api } from "../lib/api";

const propertyData = {
  Prospectivity: { color: "#ff5d3b" }, Porosity: { color: "#ff8b4c" },
  Permeability: { color: "#48c9b0" }, Saturation: { color: "#53a9ff" }, Facies: { color: "#e7c15a" },
};
type Property = keyof typeof propertyData;
type ProspectCell = { x_km: number; y_km: number; depth_ft: number; layer: number; score: number; porosity: number; permeability_md: number; oil_saturation: number; confidence: number; formation: string };
type Candidate = ProspectCell & { id: string; risk: string; factors: Record<string, number> };
type ProspectVolume = { engine: string; mode: "DEMO" | "SCIENTIFIC" | "MEASURED"; dataset: string; cells: ProspectCell[]; candidates: Candidate[]; grid: { cell_count: number; nx: number; ny: number; nz: number }; disclaimer: string };

export function ReservoirIntelligence() {
  const [property, setProperty] = useState<Property>("Prospectivity");
  const [scale, setScale] = useState(3);
  const [volume, setVolume] = useState<ProspectVolume | null>(null);
  const [engineError, setEngineError] = useState("");
  const [formationFile, setFormationFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadMsg, setUploadMsg] = useState("");
  const [studyMeta, setStudyMeta] = useState({ name: "Field study", crs: "EPSG:32755", xy_unit: "m", depth_unit: "m", depth_reference: "TVDSS" });
  const current = propertyData[property];
  const scales = ["Pore", "Core", "Well", "Seismic", "Field"];

  const loadVolume = () => {
    setEngineError("");
    return api.prospectivityVolume().then(setVolume).catch(e => setEngineError(String(e)));
  };
  useEffect(() => { void loadVolume(); }, []);

  const readFile = (file: File) => new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(reader.error);
    reader.readAsText(file);
  });

  const uploadDataset = async () => {
    if (!formationFile) { setUploadMsg("Select the formation CSV first."); return; }
    setUploading(true); setUploadMsg("Validating and rebuilding the 3D model…");
    try {
      const formation_csv = await readFile(formationFile);
      const header = formation_csv.split(/\r?\n/, 1)[0].toLowerCase();
      const required = ["well_id", "x", "y", "top_depth", "base_depth", "formation", "porosity", "permeability", "water_saturation", "oil_saturation"];
      const missing = required.filter(name => !header.includes(name));
      if (missing.length) throw new Error(`Missing columns: ${missing.join(", ")}`);
      const result = await api.activateScientificStudy({ ...studyMeta, csv_text: formation_csv }) as any;
      if (!result.valid) throw new Error((result.errors || ["Scientific QC failed"]).join(" · "));
      setUploadMsg(`SCIENTIFIC · ${result.study_id} · ${result.rows} intervals / ${result.wells} wells · SHA ${result.sha256.slice(0, 10)}`);
    } catch (e) { setUploadMsg(e instanceof Error ? e.message : "Could not load this dataset."); }
    finally { setUploading(false); }
  };

  const loadForce = async () => {
    setUploading(true); setUploadMsg("Loading 118 FORCE wells…");
    try {
      const d = await api.force2020Summary() as any;
      if (!d.available) throw new Error(d.message || "FORCE dataset unavailable");
      const usable = d.intervals.filter((r:any) => r.x_loc != null && r.y_loc != null && r.z_loc != null && r.hci_score != null);
      const minX = Math.min(...usable.map((r:any)=>r.x_loc)), minY = Math.min(...usable.map((r:any)=>r.y_loc));
      const cells: ProspectCell[] = usable.map((r:any) => ({ x_km:(r.x_loc-minX)/1000, y_km:(r.y_loc-minY)/1000, depth_ft:Math.abs(r.z_loc)*3.28084, layer:Number(r.FORCE_2020_LITHOFACIES_LITHOLOGY || 0), score:r.hci_score, porosity:Number(r.NPHI || 0)*100, permeability_md:0, oil_saturation:0, confidence:Number(r.FORCE_2020_LITHOFACIES_CONFIDENCE || 0), formation:`Facies ${r.FORCE_2020_LITHOFACIES_LITHOLOGY ?? "unknown"}` }));
      const best = [...usable].sort((a:any,b:any)=>b.hci_score-a.hci_score).filter((r:any,i:number,a:any[])=>a.findIndex(q=>q.well_id===r.well_id)===i).slice(0,6);
      const candidates: Candidate[] = best.map((r:any,i:number) => ({ ...cells[usable.indexOf(r)], id:`P-${String(i+1).padStart(2,"0")}`, risk:"SCREENING", factors:{ reservoir:r.hci_score, hydrocarbon:r.hci_score, rock_quality:Number(r.NPHI||0)*100, trap:0, seal:0, charge:0, data_confidence:Number(r.FORCE_2020_LITHOFACIES_CONFIDENCE||0) } }));
      setVolume({ engine:"FORCE 2020 Log Screening", mode:"MEASURED", dataset:d.dataset, cells, candidates, grid:{cell_count:cells.length,nx:d.well_count,ny:1,nz:d.interval_count}, disclaimer:d.disclaimer });
      setUploadMsg(`${d.well_count} wells · ${d.interval_count.toLocaleString()} depth intervals loaded from measured LAS curves.`);
    } catch(e) { setUploadMsg(e instanceof Error?e.message:"Could not load FORCE data"); }
    finally { setUploading(false); }
  };

  const plot = useMemo(() => {
    if (!volume) return null;
    const fields: Record<Property, keyof ProspectCell> = { Prospectivity: "score", Porosity: "porosity", Permeability: "permeability_md", Saturation: "oil_saturation", Facies: "layer" };
    const cells = volume.cells.filter(c => property !== "Prospectivity" || c.score >= 18);
    const key = fields[property];
    return [{
      type: "scatter3d", mode: "markers", x: cells.map(c => c.x_km), y: cells.map(c => c.y_km), z: cells.map(c => -c.depth_ft),
      text: cells.map(c => `${c.formation}<br>Prospectivity ${c.score}%<br>ϕ ${c.porosity}% · So ${c.oil_saturation}%`), hovertemplate: "%{text}<extra></extra>",
      marker: { size: 3.3, color: cells.map(c => Number(c[key])), colorscale: property === "Prospectivity" ? [[0,"#15242d"],[.35,"#278a75"],[.6,"#e5bd4e"],[.8,"#f0783e"],[1,"#ff332f"]] : "Turbo", opacity: .62, colorbar: { title: property, thickness: 8, len: .55, tickfont: { color: "#87919a", size: 8 }, titlefont: { color: "#87919a", size: 9 } } }
    }, {
      type: "scatter3d", mode: "markers+text", x: volume.candidates.map(c => c.x_km), y: volume.candidates.map(c => c.y_km), z: volume.candidates.map(c => -c.depth_ft), text: volume.candidates.map(c => c.id), textposition: "top center",
      hovertemplate: volume.candidates.map(c => `${c.id}<br>Score ${c.score}%<br>${c.formation}<extra></extra>`), marker: { size: 7, color: "#fff", symbol: "diamond", line: { color: "#ff5d3b", width: 3 } }, textfont: { color: "#fff", size: 9 }, showlegend: false,
    }];
  }, [volume, property]);
  const top = volume?.candidates[0];

  return <main className="reservoir-page" style={{ "--property-color": current.color } as React.CSSProperties}>
    <SiteNav current="reservoir" />
    <header className="reservoir-head"><div><div className="eyebrow"><span /> OIL PROSPECTIVITY ENGINE 3D</div><h1>See the system.<br /><em>Rank the prospects.</em></h1></div><p>Cell-by-cell petroleum-system risking conditioned by active formation data, rock quality, charge, trap, seal and uncertainty.</p></header>
    <section className="reservoir-workspace">
      <aside className="res-sidebar">
        <label>PROPERTY MODEL</label>
        {(Object.keys(propertyData) as Property[]).map(p => <button key={p} className={property === p ? "active" : ""} onClick={() => setProperty(p)}><i />{p}<span>›</span></button>)}
        <label>CONDITIONING DATA</label>
        <div className="source"><i /><span><b>Formation model</b><small>Active CSV · petrophysics</small></span><em>●</em></div>
        <div className="source"><i /><span><b>Well control</b><small>5 control locations</small></span><em>●</em></div>
        <div className="source"><i /><span><b>Structural model</b><small>Trap & closure realization</small></span><em>●</em></div>
        <button className="force-load" onClick={loadForce} disabled={uploading}>LOAD FORCE 2020 · 118 LAS</button>
        <div className="prospect-upload">
          <span>LOAD STUDY DATA</span>
          <input className="study-name" value={studyMeta.name} aria-label="Study name" onChange={e => setStudyMeta({...studyMeta,name:e.target.value})} />
          <label className={formationFile ? "selected" : ""}><b>{formationFile?.name || "Spatial well intervals CSV *"}</b><small>Coordinates + petrophysics</small><input type="file" accept=".csv,text/csv" onChange={e => setFormationFile(e.target.files?.[0] || null)} /></label>
          <input className="study-name" value={studyMeta.crs} aria-label="Coordinate reference system" onChange={e => setStudyMeta({...studyMeta,crs:e.target.value})} />
          <div className="study-units"><select value={studyMeta.xy_unit} onChange={e=>setStudyMeta({...studyMeta,xy_unit:e.target.value})}><option value="m">XY metres</option><option value="ft">XY feet</option></select><select value={studyMeta.depth_unit} onChange={e=>setStudyMeta({...studyMeta,depth_unit:e.target.value})}><option value="m">Depth metres</option><option value="ft">Depth feet</option></select></div>
          <select value={studyMeta.depth_reference} onChange={e=>setStudyMeta({...studyMeta,depth_reference:e.target.value})}><option>TVDSS</option><option>TVD</option><option>MD</option></select>
          <button onClick={uploadDataset} disabled={uploading || !formationFile}>{uploading ? "RUNNING QC…" : "VALIDATE & ACTIVATE"}</button>
          {uploadMsg && <p>{uploadMsg}</p>}
          <details><summary>Scientific schema</summary><code>well_id, x, y, top_depth, base_depth, formation, porosity, permeability, water_saturation, oil_saturation</code></details>
        </div>
        <div className="model-health"><span>ENGINE STATUS <b>{volume ? "LIVE" : engineError ? "ERROR" : "LOADING"}</b></span><div><i /></div><small>{volume ? `${volume.grid.cell_count.toLocaleString()} cells evaluated` : "Building 3D volume…"}</small></div>
      </aside>
      <div className="res-main">
        <div className="res-toolbar"><div><b>ACTIVE FIELD MODEL</b><span>{volume?.dataset || "Loading dataset…"}</span></div><div className="property-tabs">{(Object.keys(propertyData) as Property[]).map(p => <button className={property === p ? "active" : ""} onClick={() => setProperty(p)} key={p}>{p}</button>)}</div><button className="export-model">Export model ↗</button></div>
        <div className="model-view">
          {plot ? <Plot data={plot as any[]} layout={{ autosize: true, margin: { l: 0, r: 0, t: 0, b: 0 }, paper_bgcolor: "transparent", plot_bgcolor: "transparent", showlegend: false, scene: { bgcolor: "transparent", aspectmode: "manual", aspectratio: { x: 1.4, y: 1, z: .72 }, camera: { eye: { x: 1.45, y: 1.35, z: .9 } }, xaxis: { title: "X (km)", color: "#64707a", gridcolor: "#25313a" }, yaxis: { title: "Y (km)", color: "#64707a", gridcolor: "#25313a" }, zaxis: { title: "Depth (ft)", color: "#64707a", gridcolor: "#25313a" } } }} /> : <div className="engine-loading">{engineError || "CALCULATING PETROLEUM SYSTEM VOLUME…"}</div>}
          <div className="legend"><b>{property}</b><div className="legend-bar" /><span><small>LOW</small><small>HIGH</small></span></div>
          {volume && <div className={`engine-badge ${volume.mode.toLowerCase()}`}><i /> OIL PROSPECTIVITY ENGINE 3D <b>{volume.mode}</b><span>{volume.grid.nx} × {volume.grid.ny} × {volume.grid.nz} model · {volume.disclaimer}</span></div>}
        </div>
        <div className="scale-control"><div><span>RESOLUTION EXPLORER</span><b>{scales[scale]} scale</b></div><input aria-label="Resolution scale" type="range" min="0" max="4" value={scale} onChange={e => setScale(Number(e.target.value))}/><div className="scale-labels">{scales.map((s, i) => <button className={scale === i ? "active" : ""} onClick={() => setScale(i)} key={s}><i />{s}<small>{["1–10 μm", "1–10 cm", "0.1–1 m", "10–50 m", "0.1–10 km"][i]}</small></button>)}</div></div>
      </div>
      <aside className="insights-panel">
        <div className="ins-title"><span>PROSPECT RANKING</span><i>✦</i></div>
        <div className="prediction"><small>TOP PROSPECT · {top?.id || "CALCULATING"}</small><b>{top ? `${top.score}%` : "—"}</b><span>Data confidence <em>{top ? `${top.confidence}%` : "—"}</em></span><div><i style={{ width: top ? `${top.confidence}%` : "0%" }} /></div>{top && <small className="target-meta">{top.formation} · {top.depth_ft.toLocaleString()} ft<br />X {top.x_km} / Y {top.y_km} km</small>}</div>
        {volume && <div className="candidate-list"><span>RANKED WELL CANDIDATES</span>{volume.candidates.slice(0, 4).map((c, i) => <button key={c.id}><b>{c.id}</b><i><em style={{ width: `${c.score}%` }} /></i><strong>{c.score}%</strong><small>{i === 0 ? "PRIMARY" : c.risk}</small></button>)}</div>}
        <div className="uncertainty"><span>TOP PROSPECT FACTORS</span>{top && Object.entries(top.factors).map(([name, value]) => <div key={name}><small>{name.slice(0, 8)}</small><i><b style={{ width: `${value}%` }} /></i><em>{value}%</em></div>)}</div>
        <div className="ai-note"><b><i>✦</i> ENGINE INTERPRETATION</b><p>{top ? `${top.id} ranks first at ${top.score}%: reservoir ${top.factors.reservoir}%, hydrocarbon ${top.factors.hydrocarbon}%, trap ${top.factors.trap}% and seal ${top.factors.seal}%. Confidence is constrained by distance to well control.` : "Evaluating reservoir, hydrocarbon, rock quality, trap, seal, charge and data confidence."}</p><button>Screening result — requires geological validation</button></div>
      </aside>
    </section>
  </main>;
}
