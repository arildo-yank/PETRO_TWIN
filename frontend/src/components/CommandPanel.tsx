import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type { CatalogItem, Snapshot } from "../lib/types";

const PHASES = ["RUN_IN", "JSLOT_RELEASED", "SET", "TESTED"];

export function CommandPanel({ s, onPressureTest }: { s: Snapshot; onPressureTest?: () => void }) {
  const [catalog, setCatalog] = useState<CatalogItem[]>([]);
  const [sp, setSp] = useState({
    rotation_rpm: 0,
    set_down_weight_klbf: 0,
    tubing_surface_psi: 0,
    annulus_surface_psi: 0,
    injecting: false,
    injection_temp_f: 70,
  });

  useEffect(() => {
    api.catalog().then(setCatalog);
  }, []);

  const push = (patch: Partial<typeof sp>) => {
    const next = { ...sp, ...patch };
    setSp(next);
    api.setpoints(patch);
  };

  const phaseIdx = PHASES.indexOf(s.phase);

  return (
    <div className="panel">
      <div className="head">
        <span>Tool Operation</span>
        <span className="mono" style={{ color: "var(--accent-2)" }}>{s.phase}</span>
      </div>
      <div className="body">
        <div className="phase-track">
          {PHASES.map((p, i) => (
            <div key={p} className={`phase-step ${i === phaseIdx ? "active" : i < phaseIdx ? "done" : ""}`}>
              {p.replace("_", " ")}
            </div>
          ))}
        </div>

        <div className="btn-row" style={{ marginBottom: 12 }}>
          <button className="cmd" onClick={() => api.command("RUN_IN")}>Run In</button>
          <button className="cmd" disabled={s.surface.accumulated_turns < 3}
            onClick={() => api.command("RELEASE_JSLOT")}>Release J-slot</button>
          <button className="cmd primary" disabled={!s.jslot_released}
            onClick={() => api.command("SET")}>Set Packer</button>
          <button className="cmd" disabled={s.phase !== "SET"}
            onClick={() => onPressureTest?.()}>Pressure Test</button>
          <button className="cmd danger" style={{ gridColumn: "span 2" }}
            onClick={() => api.command("UNSET")}>Equalize &amp; Unset</button>
        </div>

        <Slider label="Rotation" unit="rpm" value={sp.rotation_rpm} min={0} max={120}
          onChange={(v) => push({ rotation_rpm: v })} />
        <Slider label="Slack-off weight" unit="klbf" value={sp.set_down_weight_klbf} min={0} max={60}
          onChange={(v) => push({ set_down_weight_klbf: v })} />
        <Slider label="Tubing surface P" unit="psi" value={sp.tubing_surface_psi} min={0} max={12000} step={100}
          onChange={(v) => push({ tubing_surface_psi: v })} />
        <Slider label="Annulus surface P" unit="psi" value={sp.annulus_surface_psi} min={0} max={12000} step={100}
          onChange={(v) => push({ annulus_surface_psi: v })} />

        <label className="chk" style={{ margin: "4px 0 10px" }}>
          <input type="checkbox" checked={sp.injecting}
            onChange={(e) => push({ injecting: e.target.checked })} />
          Cold-fluid injection (thermal effect)
        </label>

        <div className="field">
          <label>Packer size</label>
          <select value={s.spec.id_key} onChange={(e) => api.spec(e.target.value)}>
            {catalog.map((c) => (
              <option key={c.id_key} value={c.id_key}>
                {c.casing_size_in}" csg · {c.packer_od_in}" OD · {c.max_working_pressure_psi} psi
              </option>
            ))}
          </select>
        </div>
      </div>
    </div>
  );
}

function Slider({ label, unit, value, min, max, step = 1, onChange }: {
  label: string; unit: string; value: number; min: number; max: number; step?: number;
  onChange: (v: number) => void;
}) {
  return (
    <div className="field">
      <label>{label} <b>{value} {unit}</b></label>
      <input type="range" min={min} max={max} step={step} value={value}
        onChange={(e) => onChange(Number(e.target.value))} />
    </div>
  );
}
