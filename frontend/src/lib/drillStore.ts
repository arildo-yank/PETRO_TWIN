/**
 * drillStore — a lightweight singleton that carries the *live* YANKCO Drilling
 * trajectory across tabs. YankcoDrilling publishes on each tick; other tabs
 * (e.g. the AI Advisor's Monte-Carlo optimizer) read the last-known state on
 * demand so their inputs come from the real steering context instead of
 * hard-coded literals.
 *
 * Deliberately event-free for reads: consumers that only need the value at an
 * action (a button click) call getDrillState() and avoid re-rendering on the
 * 4 Hz stream. A subscribe() helper is provided for live displays.
 */

export interface LiveDrillState {
  t: number;          // Date.now() at publish
  md: number;         // measured depth (m)
  tvd: number;        // true vertical depth (m)
  inc: number;        // live inclination (deg)
  azi: number;        // live azimuth (deg)
  planInc: number;    // planned inclination at current MD (deg)
  planAzi: number;    // planned azimuth at current MD (deg)
  targetInc: number;  // final planned inclination / landing target (deg)
  targetAzi: number;  // final planned azimuth (deg)
  rop: number;        // rate of penetration (m/hr)
  dls: number;        // dogleg severity (deg/30m)
}

let latest: LiveDrillState | null = null;
const listeners = new Set<(s: LiveDrillState) => void>();

export function publishDrillState(s: LiveDrillState) {
  latest = s;
  for (const fn of listeners) fn(s);
}

export function getDrillState(): LiveDrillState | null {
  return latest;
}

export function subscribeDrillState(fn: (s: LiveDrillState) => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
