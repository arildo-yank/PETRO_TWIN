import type { Snapshot } from "../lib/types";

export function PackerIntegrity({ s }: { s: Snapshot }) {
  const p = s.packer;
  const tb = s.tubing;
  return (
    <div className="panel">
      <div className="head">
        <span>Packer Integrity</span>
        <span className="mono">
          {p.energized ? (
            <>
              <b style={{ color: p.sealing ? "var(--ok)" : "var(--crit)" }}>{p.sealing ? "SEAL OK" : "SEAL LOSS"}</b>
              {" · "}
              <b style={{ color: p.holding ? "var(--ok)" : "var(--crit)" }}>{p.holding ? "HOLDING" : "PUMP-UP"}</b>
            </>
          ) : (
            <span style={{ color: "var(--text-dim)" }}>NOT SET</span>
          )}
        </span>
      </div>
      <div className="body">
        <Row label="Seal margin" value={`${p.seal_margin_psi.toFixed(0)} psi`} bad={p.energized && p.seal_margin_psi < 0} />
        <Row label="Hold margin" value={`${p.hold_margin_lbf.toLocaleString()} lbf`} bad={p.energized && p.hold_margin_lbf < 0} />
        <Row label="Hydraulic holddown" value={`${p.hydraulic_holddown_lbf.toLocaleString()} lbf`} />
        <div style={{ height: 8 }} />
        <div style={{ fontSize: 10, color: "var(--text-dim)", textTransform: "uppercase", letterSpacing: 1, marginBottom: 6 }}>
          Lubinski tubing effects
        </div>
        <Row label="Piston" value={`${tb.dl_piston_in.toFixed(2)} in`} />
        <Row label="Buckling" value={`${tb.dl_buckling_in.toFixed(2)} in`} />
        <Row label="Ballooning" value={`${tb.dl_ballooning_in.toFixed(2)} in`} />
        <Row label="Temperature" value={`${tb.dl_temperature_in.toFixed(2)} in`} />
        <Row label="Total free ΔL" value={`${tb.dl_total_free_in.toFixed(2)} in`} strong />
      </div>
    </div>
  );
}

function Row({ label, value, bad, strong }: { label: string; value: string; bad?: boolean; strong?: boolean }) {
  return (
    <div style={{ display: "flex", justifyContent: "space-between", padding: "3px 0", fontSize: 12 }}>
      <span style={{ color: "var(--text-dim)" }}>{label}</span>
      <span className="mono" style={{ color: bad ? "var(--crit)" : "var(--text)", fontWeight: strong ? 700 : 400 }}>{value}</span>
    </div>
  );
}
