import type { Snapshot } from "../lib/types";

function fmt(n: number) {
  return Math.abs(n) >= 1000 ? n.toLocaleString("en-US", { maximumFractionDigits: 0 }) : n.toFixed(0);
}

export function KPIStrip({ s }: { s: Snapshot }) {
  const util = s.packer.pressure_utilization;
  const axialUtil = Math.abs(s.tubing.packer_axial_force_lbf) / s.envelope.tensile_rating_lb;
  const utilClass = util > 0.9 ? "crit" : util > 0.75 ? "warn" : "ok";
  const axialClass = axialUtil > 0.9 ? "crit" : axialUtil > 0.75 ? "warn" : "ok";
  const pCrit = util >= 1.0 || !!s.ai?.active;   // overpressure / AI intervening → blink
  const aCrit = axialUtil >= 1.0;

  return (
    <div className="panel">
      <div className="head"><span>Downhole KPIs</span><span className="mono">TVD {fmt(s.downhole.tvd_ft)} ft</span></div>
      <div className="body">
        <div className="kpis">
          <Kpi label="Tubing P" value={fmt(s.downhole.tubing_pressure_psi)} unit="psi" />
          <Kpi label="Annulus P" value={fmt(s.downhole.annulus_pressure_psi)} unit="psi" />
          <Kpi label="Differential" value={fmt(s.downhole.differential_psi)} unit="psi" cls={utilClass} blink={pCrit} />
          <Kpi label="Axial load" value={fmt(s.tubing.packer_axial_force_lbf)} unit="lbf" cls={axialClass} blink={aCrit} />
          <Kpi label="Element ΔL" value={s.tubing.dl_total_free_in.toFixed(1)} unit="in" />
          <Kpi label="Tubing temp" value={fmt(s.downhole.tubing_temp_avg_f)} unit="°F" />
        </div>
        <div style={{ marginTop: 10 }}>
          <Meter label={`Pressure envelope · ${(util * 100).toFixed(0)}% of ${fmt(s.envelope.max_working_pressure_psi)} psi`}
            frac={util} blink={pCrit} />
          <Meter label={`Tensile envelope · ${(axialUtil * 100).toFixed(0)}% of ${fmt(s.envelope.tensile_rating_lb)} lbf`}
            frac={axialUtil} blink={aCrit} />
        </div>
      </div>
    </div>
  );
}

function Kpi({ label, value, unit, cls, blink }: { label: string; value: string; unit: string; cls?: string; blink?: boolean }) {
  return (
    <div className={`kpi ${cls || ""} ${blink ? "blink" : ""}`}>
      <div className="label">{label}</div>
      <div className="value">{value}<span className="unit">{unit}</span></div>
    </div>
  );
}

function Meter({ label, frac, blink }: { label: string; frac: number; blink?: boolean }) {
  const pct = Math.min(Math.abs(frac) * 100, 100);
  const color = frac > 0.9 ? "var(--crit)" : frac > 0.75 ? "var(--warn)" : "var(--ok)";
  return (
    <div style={{ marginBottom: 8 }}>
      <div style={{ fontSize: 10, color: "var(--text-dim)", marginBottom: 2 }}>{label}</div>
      <div className={`bar ${blink ? "blink" : ""}`}><span style={{ width: `${pct}%`, background: color }} /></div>
    </div>
  );
}
