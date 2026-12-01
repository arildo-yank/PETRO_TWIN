import { Plot } from "./Plot";
import type { History } from "../lib/useTelemetry";

const axisBase = {
  gridcolor: "#1a2029",
  zerolinecolor: "#2c3a4a",
  color: "#7c8b9c",
  tickfont: { size: 9 },
};

export function TrendChart({ h }: { h: History }) {
  const t = h.t;
  return (
    <Plot
      data={[
        { x: t, y: h.tubing_psi, name: "Tubing", line: { color: "#e8442a", width: 1.6 }, yaxis: "y" },
        { x: t, y: h.annulus_psi, name: "Annulus", line: { color: "#2a9df4", width: 1.6 }, yaxis: "y" },
        { x: t, y: h.differential_psi, name: "Differential", line: { color: "#f5a623", width: 1.6, dash: "dot" }, yaxis: "y" },
        { x: t, y: h.axial_lbf, name: "Axial load", line: { color: "#21c07a", width: 1.6 }, yaxis: "y2" },
      ] as any}
      layout={{
        margin: { l: 52, r: 52, t: 8, b: 24 },
        paper_bgcolor: "transparent",
        plot_bgcolor: "transparent",
        showlegend: true,
        legend: { orientation: "h", y: 1.14, x: 0, font: { size: 9, color: "#7c8b9c" } },
        xaxis: { ...axisBase, title: { text: "t (s)", font: { size: 9, color: "#7c8b9c" } } },
        yaxis: { ...axisBase, title: { text: "psi", font: { size: 9, color: "#7c8b9c" } } },
        yaxis2: {
          ...axisBase,
          overlaying: "y",
          side: "right",
          title: { text: "lbf", font: { size: 9, color: "#7c8b9c" } },
        },
      }}
    />
  );
}
