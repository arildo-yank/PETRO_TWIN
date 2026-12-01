import { useEffect, useRef, useState } from "react";
import type { Snapshot } from "./types";

const MAX_HISTORY = 240; // ~60 s at 4 Hz

export interface History {
  t: number[];
  tubing_psi: number[];
  annulus_psi: number[];
  differential_psi: number[];
  axial_lbf: number[];
  temp_f: number[];
}

const emptyHistory = (): History => ({
  t: [],
  tubing_psi: [],
  annulus_psi: [],
  differential_psi: [],
  axial_lbf: [],
  temp_f: [],
});

export function useTelemetry() {
  const [snap, setSnap] = useState<Snapshot | null>(null);
  const [connected, setConnected] = useState(false);
  const historyRef = useRef<History>(emptyHistory());
  const snapRef = useRef<Snapshot | null>(null);
  const [, force] = useState(0);

  useEffect(() => {
    let ws: WebSocket;
    let closed = false;

    const connect = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/ws/telemetry`);
      ws.onopen = () => setConnected(true);
      ws.onclose = () => {
        setConnected(false);
        if (!closed) setTimeout(connect, 1000);
      };
      ws.onmessage = (e) => {
        const s: Snapshot = JSON.parse(e.data);
        setSnap(s);
        snapRef.current = s;
        const h = historyRef.current;
        h.t.push(s.t);
        h.tubing_psi.push(s.downhole.tubing_pressure_psi);
        h.annulus_psi.push(s.downhole.annulus_pressure_psi);
        h.differential_psi.push(s.downhole.differential_psi);
        h.axial_lbf.push(s.tubing.packer_axial_force_lbf);
        h.temp_f.push(s.downhole.tubing_temp_avg_f);
        for (const k of Object.keys(h) as (keyof History)[]) {
          if (h[k].length > MAX_HISTORY) h[k].shift();
        }
        force((n) => n + 1);
      };
    };
    connect();
    // keepalive ping
    const ping = setInterval(() => {
      if (ws?.readyState === WebSocket.OPEN) ws.send("ping");
    }, 5000);
    return () => {
      closed = true;
      clearInterval(ping);
      ws?.close();
    };
  }, []);

  return { snap, connected, history: historyRef.current, snapRef };
}
