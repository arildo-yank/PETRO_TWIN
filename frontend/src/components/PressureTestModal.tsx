import { useEffect, useRef, useState } from "react";
import { Plot } from "./Plot";
import { api } from "../lib/api";
import type { Snapshot } from "../lib/types";

/**
 * Pressure-test chart recorder. Opens as a modal, drives a real test on the
 * twin (ramp differential to 80% MWP → hold → measure decay) and plots the
 * pressure vs. time trace like a field chart recorder, ending in PASS/FAIL.
 */
const RAMP_TIMEOUT_S = 12;
const HOLD_MS = 15000;

export function PressureTestModal({
  snapRef,
  onClose,
}: {
  snapRef: React.MutableRefObject<Snapshot | null>;
  onClose: () => void;
}) {
  const [samples, setSamples] = useState<{ t: number; p: number }[]>([]);
  const [phase, setPhase] = useState<"ramp" | "hold" | "done">("ramp");
  const [verdict, setVerdict] = useState<{ pass: boolean; decay: number; sealMargin: number; peak: number } | null>(null);
  const [target, setTarget] = useState(8000);

  const phaseRef = useRef<"ramp" | "hold" | "done">("ramp");
  const t0 = useRef(Date.now());
  const holdStart = useRef<number | null>(null);
  const holdMin = useRef(Infinity);
  const holdMax = useRef(-Infinity);
  const recorded = useRef(false);

  useEffect(() => {
    const s0 = snapRef.current;
    const mwp = s0?.envelope.max_working_pressure_psi ?? 10000;
    const tgt = Math.round(0.8 * mwp);
    setTarget(tgt);
    // drive the test: mark TESTED and ramp the differential up to the target
    api.command("TEST");
    api.setpoints({ tubing_surface_psi: tgt, annulus_surface_psi: 0 });

    const id = setInterval(() => {
      const s = snapRef.current;
      if (!s) return;
      const t = (Date.now() - t0.current) / 1000;
      const p = s.downhole.differential_psi;
      setSamples((prev) => [...prev.slice(-600), { t, p }]);

      if (phaseRef.current === "ramp") {
        if (p >= 0.97 * tgt || t > RAMP_TIMEOUT_S) {
          phaseRef.current = "hold";
          setPhase("hold");
          holdStart.current = Date.now();
          holdMin.current = p;
          holdMax.current = p;
        }
      } else if (phaseRef.current === "hold") {
        holdMin.current = Math.min(holdMin.current, p);
        holdMax.current = Math.max(holdMax.current, p);
        if (Date.now() - (holdStart.current || 0) > HOLD_MS) {
          phaseRef.current = "done";
          setPhase("done");
          const decay = holdMax.current - holdMin.current;
          const sealMargin = s.packer.seal_margin_psi;
          const pass = s.packer.sealing && sealMargin > 0 && decay < 0.03 * tgt;
          setVerdict({ pass, decay, sealMargin, peak: holdMax.current });
          if (!recorded.current) {
            recorded.current = true;
            api.memoryPressureTest({
              passed: pass,
              target: tgt,
              decay,
              seal_margin: sealMargin,
              peak: holdMax.current,
              duration: HOLD_MS / 1000,
              notes: pass
                ? "Chart-recorder pressure test passed: seal held through the hold window."
                : "Chart-recorder pressure test failed: decay or seal margin exceeded limits.",
            });
          }
        }
      }
    }, 250);
    return () => clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const t = samples.map((s) => s.t);
  const p = samples.map((s) => s.p);
  const tEnd = t.length ? t[t.length - 1] : 30;

  const statusText =
    phase === "ramp" ? "RAMPING to test pressure…"
    : phase === "hold" ? "HOLDING — monitoring for pressure decay…"
    : verdict?.pass ? "TEST PASSED" : "TEST FAILED";

  return (
    <div className="test-overlay" onClick={onClose}>
      <div className="test-card" onClick={(e) => e.stopPropagation()}>
        <div className="test-head">
          <span className="mark">PRESSURE TEST · CHART RECORDER</span>
          <span className="mono" style={{ color: "var(--accent-2)" }}>
            target {target.toLocaleString()} psi · 80% MWP
          </span>
          <button className="test-close" onClick={onClose}>✕</button>
        </div>

        <div className="test-status">
          <span className={`pill-status ${phase === "done" ? (verdict?.pass ? "ok" : "fail") : "run"}`}>
            {phase === "done" ? (verdict?.pass ? "✓ PASS" : "✕ FAIL") : "● " + phase.toUpperCase()}
          </span>
          <span className="txt">{statusText}</span>
        </div>

        <div className="test-plot">
          <Plot
            data={[
              { x: [0, Math.max(tEnd, 30)], y: [target, target], name: "Test pressure", line: { color: "#7c8b9c", width: 1, dash: "dash" }, hoverinfo: "skip" },
              { x: t, y: p, name: "Differential", line: { color: verdict ? (verdict.pass ? "#21c07a" : "#e8442a") : "#2a9df4", width: 2 }, fill: "tozeroy", fillcolor: "rgba(42,157,244,0.08)" },
            ] as any}
            layout={{
              margin: { l: 56, r: 16, t: 10, b: 34 },
              paper_bgcolor: "transparent",
              plot_bgcolor: "transparent",
              showlegend: true,
              legend: { orientation: "h", y: 1.12, font: { size: 10, color: "#7c8b9c" } },
              xaxis: { title: { text: "t (s)", font: { size: 10, color: "#7c8b9c" } }, gridcolor: "#1a2029", color: "#7c8b9c", range: [0, Math.max(tEnd, 30)] },
              yaxis: { title: { text: "differential (psi)", font: { size: 10, color: "#7c8b9c" } }, gridcolor: "#1a2029", color: "#7c8b9c", rangemode: "tozero" },
              shapes: holdStart.current
                ? [{ type: "rect", xref: "x", yref: "paper", x0: (holdStart.current - t0.current) / 1000, x1: Math.max(tEnd, 30), y0: 0, y1: 1, fillcolor: "rgba(33,192,122,0.06)", line: { width: 0 } }]
                : [],
            }}
          />
        </div>

        <div className="test-metrics">
          <Metric label="Peak differential" value={`${Math.round(verdict?.peak ?? (p.length ? Math.max(...p) : 0)).toLocaleString()} psi`} />
          <Metric label="Decay over hold" value={verdict ? `${Math.round(verdict.decay)} psi` : "—"}
            cls={verdict ? (verdict.decay < 0.03 * target ? "ok" : "fail") : ""} />
          <Metric label="Seal margin" value={verdict ? `${Math.round(verdict.sealMargin).toLocaleString()} psi` : "—"}
            cls={verdict ? (verdict.sealMargin > 0 ? "ok" : "fail") : ""} />
          <Metric label="Verdict" value={phase === "done" ? (verdict?.pass ? "PASS" : "FAIL") : "testing…"}
            cls={phase === "done" ? (verdict?.pass ? "ok" : "fail") : ""} />
        </div>
      </div>
    </div>
  );
}

function Metric({ label, value, cls }: { label: string; value: string; cls?: string }) {
  return (
    <div className={`kpi ${cls || ""}`}>
      <div className="label">{label}</div>
      <div className="value" style={{ fontSize: 16 }}>{value}</div>
    </div>
  );
}
