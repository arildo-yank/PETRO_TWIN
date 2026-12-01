import { useEffect } from "react";
import type { Snapshot } from "./types";
import { api } from "./api";
import { loadCamposData } from "./camposStore";

/**
 * Auto-pilot demo. When enabled, drives the twin through the full YANKCO workflow
 * via the real API (Run In → Set → pressurize → trigger the AI Guardian → Unset)
 * on a loop, advancing each step by watching the live snapshot. When disabled,
 * the operator controls everything manually. Reads the latest state from
 * snapRef so it never fights a stale React value.
 */
export function useDemo(
  snapRef: React.MutableRefObject<Snapshot | null>,
  enabled: boolean,
  onStep?: (label: string) => void,
) {
  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
    const step = (label: string) => { if (!cancelled) onStep?.(label); };
    const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));

    // wait until predicate(latest snapshot) is true, or timeout
    const waitFor = async (pred: (s: Snapshot) => boolean, timeout = 25000) => {
      const t0 = Date.now();
      while (!cancelled && Date.now() - t0 < timeout) {
        const s = snapRef.current;
        if (s && pred(s)) return;
        await sleep(200);
      }
    };

    const run = async () => {
      const campos = loadCamposData();
      const samples = campos?.simulation.samples ?? [];
      const source = campos
        ? campos.drilling_rows > 0 ? "drilling CSV" : "formation CSV model"
        : "YANKCO default";
      const bestDepth = campos?.simulation.summary.best_zone_depth?.[0] ?? null;
      const bestSample = bestDepth == null || samples.length === 0
        ? samples[0]
        : samples.reduce((best, row) =>
          Math.abs(row.depth - bestDepth) < Math.abs(best.depth - bestDepth) ? row : best, samples[0]);
      const csvPressure = bestSample?.pressure ?? 7000;
      const testPressure = clamp(csvPressure, 5500, 8500);
      const guardianPressure = clamp(Math.max(testPressure + 3200, 11200), 10500, 12500);

      while (!cancelled) {
        // 1) RUN IN — spin the string up to release turns
        step(`Running in — ${source} loaded${campos ? ` · target ${campos.simulation.summary.target_depth.toLocaleString()} ft` : ""}`);
        await api.command("RUN_IN");
        await api.setpoints({ rotation_rpm: 90, tubing_surface_psi: 0, annulus_surface_psi: 0, set_down_weight_klbf: 0 });
        await waitFor((s) => s.surface.accumulated_turns >= 3);
        if (cancelled) break;

        // 2) RELEASE J-SLOT
        step("Releasing J-slot");
        await api.command("RELEASE_JSLOT");
        await sleep(1600);

        // 3) SET PACKER — slack off weight, energize element
        step(`Setting the packer${campos ? ` through ${campos.simulation.summary.best_zone}` : ""} — slacking off weight`);
        await api.setpoints({ set_down_weight_klbf: 40, rotation_rpm: 0 });
        await sleep(1600);
        await api.command("SET");
        await waitFor((s) => s.packer.energized, 8000);
        await sleep(1500);

        // 4) PRESSURIZE within the envelope — Lubinski effects respond
        step(`Pressurizing tubing from ${source} program — ${testPressure.toFixed(0)} psi`);
        await api.setpoints({ tubing_surface_psi: testPressure });
        await waitFor((s) => Math.abs(s.downhole.differential_psi) > testPressure * 0.9, 18000);
        await sleep(2500);

        // 5) PRESSURE TEST
        step("Pressure test");
        await api.command("TEST");
        await sleep(2500);

        // 6) OVERPRESSURE — trip the envelope, then hand off to the AI Guardian
        step(`Forcing overpressure from ${source} risk case — AI Guardian will take over`);
        const ev0 = snapRef.current?.ai?.events ?? 0;
        await api.setpoints({ tubing_surface_psi: guardianPressure });
        await waitFor((s) => (s.ai?.events ?? 0) > ev0, 25000);   // AI engaged
        if (cancelled) break;
        step("AI Guardian bleeding pressure back inside the envelope…");
        await waitFor((s) => !s.ai?.active, 25000);               // AI returned control
        await sleep(2000);

        // 7) EQUALIZE & UNSET — reset for the next cycle
        step("Equalize & unset — resetting for the next cycle");
        await api.command("UNSET");
        await api.setpoints({ tubing_surface_psi: 0, annulus_surface_psi: 0, set_down_weight_klbf: 0, rotation_rpm: 0 });
        await sleep(3500);
      }
    };
    run();
    return () => { cancelled = true; };
  }, [enabled, snapRef, onStep]);
}
