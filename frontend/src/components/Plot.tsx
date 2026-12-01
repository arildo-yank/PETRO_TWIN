import { useEffect, useRef } from "react";
import Plotly from "plotly.js-dist-min";

interface Props {
  data: any[];
  layout: any;
}

export function Plot({ data, layout }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const sig = useRef<string>("");

  useEffect(() => {
    if (!ref.current) return;
    // The parent re-renders every 4s (setInterval load), handing us brand-new
    // data/layout object literals each time. Re-running Plotly.react on a gl3d
    // (WebGL 3D) plot re-inits the scene and DETACHES the mouse orbit/zoom
    // handlers — so after the first refresh you can still hover but can no
    // longer rotate or zoom. Skip the redundant react when the content is
    // byte-identical; only re-plot when the data/layout actually changed.
    const next = JSON.stringify({ data, layout });
    if (next === sig.current) return;
    sig.current = next;
    // uirevision also keeps the user's camera/zoom across genuine data updates.
    Plotly.react(ref.current, data, { uirevision: "keep", ...layout }, {
      displayModeBar: false,
      responsive: true,
      scrollZoom: true,
    });
  }, [data, layout]);

  useEffect(() => {
    const el = ref.current;
    return () => {
      if (el) Plotly.purge(el);
    };
  }, []);

  return <div ref={ref} style={{ width: "100%", height: "100%" }} />;
}
