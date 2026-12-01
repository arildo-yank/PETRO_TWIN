"""
Simulation engine — orchestrates the RTTS digital twin in real time.

Integrates the wellbore, tubing (Lubinski) and packer models on a fixed time
step, driven by operator setpoints, and emits a telemetry snapshot + alarm set
each tick. Setpoints are approached with realistic ramp rates so the twin reads
like live field telemetry rather than instantaneous jumps.
"""
from __future__ import annotations

import random
import threading
import time
from dataclasses import dataclass, field


def _gauge(v: float, frac: float = 0.0015, floor: float = 4.0) -> float:
    """Realistic gauge noise on a *reported* reading (observation layer only —
    never fed back into the physics/control). Real downhole gauges are never
    perfectly flat, so this makes the trends breathe like live field telemetry."""
    amp = max(abs(v) * frac, floor)
    return v + random.uniform(-amp, amp)

from .datasheet import PackerSpec, get_spec
from .packer import PackerModel, PackerPhase
from .tubing import TubingString
from .wellbore import Wellbore


def _approach(current: float, target: float, max_rate: float, dt: float) -> float:
    step = max_rate * dt
    if abs(target - current) <= step:
        return target
    return current + step * (1.0 if target > current else -1.0)


@dataclass
class Setpoints:
    target_depth_ft: float = 9_500.0
    rotation_rpm: float = 0.0
    set_down_weight_klbf: float = 0.0        # slack-off weight (klbf)
    tubing_surface_psi: float = 0.0
    annulus_surface_psi: float = 0.0
    tubing_fluid_ppg: float = 9.2
    annulus_fluid_ppg: float = 9.2
    injecting: bool = False
    injection_temp_f: float = 70.0


@dataclass
class SimulationEngine:
    spec: PackerSpec = field(default_factory=lambda: get_spec())
    dt: float = 0.25

    def __post_init__(self):
        self._lock = threading.Lock()
        self.well = Wellbore(tvd_ft=9_500.0)
        self.tubing = TubingString(
            length_ft=self.well.tvd_ft,
            packer_bore_in=self.spec.packer_id_in,
            casing_id_in=self.spec.min_casing_id_in,
        )
        self.packer = PackerModel(
            packer_od_in=self.spec.packer_od_in,
            packer_bore_in=self.spec.packer_id_in,
            casing_id_in=self.spec.min_casing_id_in,
            max_working_pressure_psi=self.spec.max_working_pressure_psi,
            tensile_rating_lb=self.spec.tensile_rating_lb,
        )
        self.setpoints = Setpoints(target_depth_ft=self.well.tvd_ft)

        # live state
        self.t = 0.0
        self.phase = PackerPhase.RUN_IN
        self.depth_ft = self.well.tvd_ft - 30.0
        self.rotation_rpm = 0.0
        self.accumulated_turns = 0.0
        self.set_down_weight_lbf = 0.0
        self.tubing_surface_psi = 0.0
        self.annulus_surface_psi = 0.0
        self.tubing_temp_avg_f = self._geothermal_avg()
        self.jslot_released = False

        # autonomous AI guardian (overpressure protection)
        self.ai_active = False
        self.ai_thought = "Monitoring — envelope nominal."
        self.ai_events = 0
        self.ai_log: list[dict] = []   # rolling trail of guardian events

        # reference condition captured at SET (for Lubinski deltas)
        self._ref = None
        self._last_snapshot: dict | None = None

        # episodic-memory transition tracking
        self._prev_ai_active = False
        self._prev_phase = self.phase.value
        self._takeover_t0 = 0.0

    # ---- helpers ---------------------------------------------------------
    def _geothermal_avg(self) -> float:
        return 0.5 * (self.well.surface_temp_f + self.well.bottomhole_static_temp_f)

    def _tubing_at_packer(self) -> float:
        return self.tubing_surface_psi + self.well.hydrostatic_psi(
            self.well.tvd_ft, self.setpoints.tubing_fluid_ppg
        )

    def _annulus_at_packer(self) -> float:
        return self.annulus_surface_psi + self.well.hydrostatic_psi(
            self.well.tvd_ft, self.setpoints.annulus_fluid_ppg
        )

    # ---- command surface -------------------------------------------------
    def set_command(self, command: str) -> dict:
        with self._lock:
            command = command.upper()
            if command == "RUN_IN":
                self.phase = PackerPhase.RUN_IN
                self.jslot_released = False
                self.setpoints.set_down_weight_klbf = 0.0
            elif command == "RELEASE_JSLOT":
                # requires accumulated right-hand rotation
                if self.accumulated_turns >= 3.0:
                    self.jslot_released = True
                    self.phase = PackerPhase.JSLOT_RELEASED
                else:
                    return {"ok": False, "reason": "need >=3 right-hand turns first"}
            elif command == "SET":
                if not self.jslot_released:
                    return {"ok": False, "reason": "release J-slot before setting"}
                self.phase = PackerPhase.SET
                self.setpoints.set_down_weight_klbf = max(
                    self.setpoints.set_down_weight_klbf, 25.0
                )
                self._capture_reference()
            elif command == "TEST":
                if self.phase != PackerPhase.SET:
                    return {"ok": False, "reason": "packer must be SET to test"}
                self.phase = PackerPhase.TESTED
            elif command == "UNSET":
                self.phase = PackerPhase.UNSET
                self.jslot_released = False
                self.setpoints.set_down_weight_klbf = 0.0
                self.setpoints.tubing_surface_psi = 0.0
                self.setpoints.annulus_surface_psi = 0.0
                self._ref = None
            else:
                return {"ok": False, "reason": f"unknown command {command}"}
            return {"ok": True, "phase": self.phase.value}

    def update_setpoints(self, **kwargs) -> dict:
        with self._lock:
            for key, value in kwargs.items():
                if hasattr(self.setpoints, key) and value is not None:
                    setattr(self.setpoints, key, value)
            return {"ok": True}

    def load_spec(self, id_key: str) -> dict:
        with self._lock:
            self.spec = get_spec(id_key)
            # Rebuild ONLY the spec-dependent physics models (tubing + packer),
            # preserving the live operating state (t, phase, setpoints, pressures)
            # so changing the packer size re-rates the twin in place instead of
            # resetting the whole simulation and desyncing the UI sliders.
            self.tubing = TubingString(
                length_ft=self.well.tvd_ft,
                packer_bore_in=self.spec.packer_id_in,
                casing_id_in=self.spec.min_casing_id_in,
            )
            self.packer = PackerModel(
                packer_od_in=self.spec.packer_od_in,
                packer_bore_in=self.spec.packer_id_in,
                casing_id_in=self.spec.min_casing_id_in,
                max_working_pressure_psi=self.spec.max_working_pressure_psi,
                tensile_rating_lb=self.spec.tensile_rating_lb,
            )
            return {"ok": True, "spec": self.spec.to_dict()}

    def _capture_reference(self):
        self._ref = {
            "pi_surface": self.tubing_surface_psi,
            "pi_packer": self._tubing_at_packer(),
            "po_surface": self.annulus_surface_psi,
            "po_packer": self._annulus_at_packer(),
            "temp_avg": self.tubing_temp_avg_f,
        }

    # ---- autonomous AI guardian ------------------------------------------
    def _ai_guardian(self) -> None:
        """Active-AI overpressure protection. When the differential breaches the
        packer's max working pressure, the AI *takes over*: it overrides the
        driving surface-pressure setpoint to bleed the differential back inside
        the envelope, narrating each action. Control returns to the operator
        once the differential is safely back in band (hysteresis at 85%)."""
        mwp = self.spec.max_working_pressure_psi
        if mwp <= 0:
            return
        differential = self._tubing_at_packer() - self._annulus_at_packer()
        util = abs(differential) / mwp
        RELEASE = 0.85  # hand control back below this
        TARGET = 0.80   # bleed down to this (below RELEASE so the cycle completes)

        # engage the moment the envelope is breached
        if util >= 1.0 and not self.ai_active:
            self.ai_active = True
            self.ai_events += 1
            side = "tubing" if differential >= 0 else "annulus"
            self._ai_log(f"⚠ OVERPRESSURE ({util*100:.0f}%) — AI took over, bleeding {side}.")

        if self.ai_active:
            if util < RELEASE:  # safely back in band → hand control back
                self.ai_active = False
                self.ai_thought = (
                    f"Envelope restored — Δ back to {util * 100:.0f}% of MWP. "
                    "Control returned to operator."
                )
                self._ai_log(f"✓ Envelope restored ({util*100:.0f}%) — control returned to operator.")
                return
            # keep bleeding the driving surface pressure toward the TARGET
            sign = 1.0 if differential >= 0 else -1.0
            target_diff = TARGET * mwp * sign
            delta = target_diff - differential  # <0 → reduces magnitude
            if differential >= 0:  # tubing side driving → bleed tubing surface
                self.setpoints.tubing_surface_psi = max(0.0, self.tubing_surface_psi + delta)
                side = "tubing"
            else:                  # annulus side driving → bleed annulus surface
                self.setpoints.annulus_surface_psi = max(0.0, self.annulus_surface_psi - delta)
                side = "annulus"
            if util >= 1.0:
                self.ai_thought = (
                    f"OVERPRESSURE — AI CONTROL ENGAGED: bleeding {side} surface pressure "
                    f"to restore the {mwp:.0f} psi envelope (Δ {abs(differential):.0f} psi · "
                    f"{util * 100:.0f}%)."
                )
            else:
                self.ai_thought = (
                    f"AI stabilizing — bleeding {side} pressure, Δ at {util * 100:.0f}% of MWP."
                )
        else:
            self.ai_thought = (
                f"Watching — differential at {util * 100:.0f}% of MWP."
                if util > 0.9 else "Monitoring — envelope nominal."
            )

    def _ai_log(self, msg: str) -> None:
        self.ai_log.append({"t": round(self.t, 1), "msg": msg})
        if len(self.ai_log) > 12:
            self.ai_log = self.ai_log[-12:]

    def release_ai(self) -> dict:
        """Operator override — take control back from the guardian."""
        with self._lock:
            if self.ai_active:
                self.ai_active = False
                self.ai_thought = "Control returned to operator (manual override)."
                self._ai_log("↩ Operator took back control (manual override).")
            return {"ok": True, "ai_active": self.ai_active}

    # ---- integration -----------------------------------------------------
    def step(self) -> dict:
        with self._lock:
            dt = self.dt
            self._ai_guardian()   # AI may override setpoints before actuation
            sp = self.setpoints

            # kinematics & loads approach their setpoints
            self.rotation_rpm = _approach(self.rotation_rpm, sp.rotation_rpm, 30.0, dt)
            self.accumulated_turns += self.rotation_rpm / 60.0 * dt
            self.set_down_weight_lbf = _approach(
                self.set_down_weight_lbf, sp.set_down_weight_klbf * 1000.0, 8_000.0, dt
            )
            self.tubing_surface_psi = _approach(
                self.tubing_surface_psi, sp.tubing_surface_psi, 500.0, dt
            )
            self.annulus_surface_psi = _approach(
                self.annulus_surface_psi, sp.annulus_surface_psi, 500.0, dt
            )

            # temperature relaxation (injection cooling vs. geothermal recovery)
            geo = self._geothermal_avg()
            if sp.injecting:
                target_temp = sp.injection_temp_f + 0.30 * (
                    self.well.bottomhole_static_temp_f - sp.injection_temp_f
                )
            else:
                target_temp = geo
            self.tubing_temp_avg_f = _approach(
                self.tubing_temp_avg_f, target_temp, 4.0, dt
            )

            self.t += dt
            snap = self._snapshot()
            self._record_episodes(snap)
            self._last_snapshot = snap
            return snap

    def _record_episodes(self, snap: dict) -> None:
        """Turn guardian/phase transitions into episodic memory (best-effort;
        never let memory I/O disturb the sim loop)."""
        try:
            from ..agent.memory_integration import get_memory
            mem = get_memory()
        except Exception:
            return
        try:
            if self.ai_active and not self._prev_ai_active:
                mem.record_takeover(snap, self.ai_thought,
                                    0.80 * self.spec.max_working_pressure_psi)
                self._takeover_t0 = self.t
            elif not self.ai_active and self._prev_ai_active:
                mem.record_return(snap, self.ai_thought, self.t - self._takeover_t0)
            self._prev_ai_active = self.ai_active

            if self.phase.value != self._prev_phase:
                if self.phase == PackerPhase.SET:
                    mem.record_set_packer(snap)
                elif self.phase == PackerPhase.TESTED:
                    mem.record_pressure_test(snap, {})
                self._prev_phase = self.phase.value
        except Exception:
            pass

    # ---- observation -----------------------------------------------------
    def _snapshot(self) -> dict:
        tub_p = self._tubing_at_packer()
        ann_p = self._annulus_at_packer()
        differential = tub_p - ann_p  # >0: below-packer higher (pumps up)

        # Lubinski effects vs. reference (zero until SET captured)
        if self._ref:
            lub = self.tubing.compute(
                d_pi_surface=self.tubing_surface_psi - self._ref["pi_surface"],
                d_pi_packer=tub_p - self._ref["pi_packer"],
                d_po_surface=self.annulus_surface_psi - self._ref["po_surface"],
                d_po_packer=ann_p - self._ref["po_packer"],
                d_temp_avg=self.tubing_temp_avg_f - self._ref["temp_avg"],
                mud_ppg=self.setpoints.tubing_fluid_ppg,
                anchored=True,
            )
        else:
            lub = {
                "dl_piston_in": 0.0, "dl_buckling_in": 0.0,
                "dl_ballooning_in": 0.0, "dl_temperature_in": 0.0,
                "dl_total_free_in": 0.0, "piston_force_lbf": 0.0,
                "fictitious_force_lbf": 0.0, "packer_axial_force_lbf": 0.0,
                "neutral_point_ft": 0.0,
            }

        pk = self.packer.evaluate(self.phase, self.set_down_weight_lbf, differential)
        alarms = self._alarms(differential, pk, lub)

        # reported gauge readings carry realistic noise (observation layer only;
        # alarms, envelope % and the AI guardian above all use the clean values)
        tub_r = _gauge(tub_p)
        ann_r = _gauge(ann_p)
        tub_out = {k: round(v, 2) for k, v in lub.items()}
        if abs(tub_out.get("packer_axial_force_lbf", 0.0)) > 1.0:  # noise axial only when loaded
            tub_out["packer_axial_force_lbf"] = round(_gauge(tub_out["packer_axial_force_lbf"], 0.0015, 25.0), 0)

        return {
            "t": round(self.t, 2),
            "phase": self.phase.value,
            "jslot_released": self.jslot_released,
            "spec": self.spec.to_dict(),
            "surface": {
                "rotation_rpm": round(self.rotation_rpm, 1),
                "accumulated_turns": round(self.accumulated_turns, 2),
                "set_down_weight_klbf": round(self.set_down_weight_lbf / 1000.0, 1),
                "tubing_surface_psi": round(self.tubing_surface_psi, 0),
                "annulus_surface_psi": round(self.annulus_surface_psi, 0),
            },
            "downhole": {
                "tvd_ft": self.well.tvd_ft,
                "tubing_pressure_psi": round(tub_r, 0),
                "annulus_pressure_psi": round(ann_r, 0),
                "differential_psi": round(tub_r - ann_r, 0),
                "hydrostatic_psi": round(self.well.hydrostatic_at_packer_psi, 0),
                "tubing_temp_avg_f": round(_gauge(self.tubing_temp_avg_f, 0.0004, 0.15), 1),
                "bht_f": round(self.well.bottomhole_static_temp_f, 1),
            },
            "packer": pk,
            "tubing": {k: round(v, 2) for k, v in lub.items()},
            "physics": self._profiles(lub),
            "alarms": alarms,
            "envelope": {
                "max_working_pressure_psi": self.spec.max_working_pressure_psi,
                "tensile_rating_lb": self.spec.tensile_rating_lb,
            },
            "ai": {
                "active": self.ai_active,
                "thought": self.ai_thought,
                "events": self.ai_events,
                "log": list(self.ai_log),
            },
        }

    def _profiles(self, lub: dict, n: int = 40) -> dict:
        """Vertical profiles from surface to the packer (TVD), for the 3D
        depth-profiler. Pressure is hydrostatic + applied surface pressure;
        temperature is the geothermal static line and the tubing-fluid line
        (geothermal shape shifted to the current tubing-fluid average, so it
        cools when injecting); axial load accumulates with depth toward the
        Lubinski packer force, with the neutral point marked for buckling."""
        tvd = self.well.tvd_ft
        tub_ppg = self.setpoints.tubing_fluid_ppg
        ann_ppg = self.setpoints.annulus_fluid_ppg
        geo_avg = self._geothermal_avg()
        shift = self.tubing_temp_avg_f - geo_avg  # <0 when injecting cold
        f_packer = lub.get("packer_axial_force_lbf", 0.0)
        np_ft = lub.get("neutral_point_ft", 0.0)

        depth, p_tub, p_ann, t_fluid, t_geo, axial = [], [], [], [], [], []
        for i in range(n):
            z = tvd * i / (n - 1)
            geo = self.well.static_temp_f(z)
            depth.append(round(z, 0))
            p_tub.append(round(self.tubing_surface_psi + self.well.hydrostatic_psi(z, tub_ppg), 0))
            p_ann.append(round(self.annulus_surface_psi + self.well.hydrostatic_psi(z, ann_ppg), 0))
            t_geo.append(round(geo, 1))
            t_fluid.append(round(max(self.well.surface_temp_f - 5.0, geo + shift), 1))
            axial.append(round(f_packer * (z / tvd), 0))
        return {
            "n": n, "tvd_ft": tvd,
            "depth_ft": depth,
            "pressure_tubing_psi": p_tub,
            "pressure_annulus_psi": p_ann,
            "temp_fluid_f": t_fluid,
            "temp_geothermal_f": t_geo,
            "axial_force_lbf": axial,
            "neutral_point_ft": round(np_ft, 0),
        }

    def _alarms(self, differential: float, pk: dict, lub: dict) -> list[dict]:
        alarms: list[dict] = []
        util = pk["pressure_utilization"]
        if abs(differential) > self.spec.max_working_pressure_psi:
            alarms.append({"level": "critical", "code": "OVERPRESSURE",
                           "msg": f"Differential {abs(differential):.0f} psi exceeds "
                                  f"MWP {self.spec.max_working_pressure_psi:.0f} psi"})
        elif util > 0.9:
            alarms.append({"level": "warning", "code": "PRESSURE_HIGH",
                           "msg": f"Differential at {util*100:.0f}% of MWP"})

        if pk["energized"] and not pk["sealing"]:
            alarms.append({"level": "critical", "code": "SEAL_LOSS",
                           "msg": f"Element seal margin {pk['seal_margin_psi']:.0f} psi "
                                  f"— insufficient set weight for differential"})
        if pk["energized"] and not pk["holding"]:
            alarms.append({"level": "critical", "code": "PUMP_UP_RISK",
                           "msg": f"Hold margin {pk['hold_margin_lbf']:.0f} lbf — "
                                  f"tool may be pumped up the hole"})

        axial = abs(lub["packer_axial_force_lbf"])
        if axial > self.spec.tensile_rating_lb:
            alarms.append({"level": "critical", "code": "TUBING_OVERLOAD",
                           "msg": f"Packer axial load {axial:.0f} lbf exceeds tensile "
                                  f"rating {self.spec.tensile_rating_lb:.0f} lbf"})
        elif axial > 0.75 * self.spec.tensile_rating_lb:
            alarms.append({"level": "warning", "code": "AXIAL_HIGH",
                           "msg": f"Packer axial load at "
                                  f"{axial/self.spec.tensile_rating_lb*100:.0f}% of rating"})

        if lub["fictitious_force_lbf"] > 0 and pk["energized"]:
            alarms.append({"level": "info", "code": "BUCKLING",
                           "msg": f"Helical buckling below neutral point at "
                                  f"{lub['neutral_point_ft']:.0f} ft"})
        return alarms

    def latest(self) -> dict:
        with self._lock:
            return self._last_snapshot or self._snapshot()
