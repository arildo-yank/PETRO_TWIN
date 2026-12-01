"""
RTTS packer setting model — J-slot / mechanical slips / packing element.

Models the published operating principle of the RTTS hookwall packer:
  * Run slightly below setting depth, pick up and rotate (right-hand) to index
    the automatic J-slot and release the tool for setting.
  * Slack off weight — the mechanical slips take hold and the packing element is
    compressed against the casing wall (energized).
  * Hydraulic holddown slips resist the tool being pumped up the hole when
    pressure is applied from below.

The model turns operator setpoints (rotation, slack-off weight) and the downhole
differential pressure into physically-meaningful integrity metrics:
  * element contact stress vs. differential  -> seal margin
  * slip + hydraulic holddown capacity vs. pressure-area upward force -> hold margin
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum


class PackerPhase(str, Enum):
    RUN_IN = "RUN_IN"                 # tripping / repositioning, tool free
    JSLOT_RELEASED = "JSLOT_RELEASED"  # right-hand rotation indexed the J-slot
    SET = "SET"                      # slips set, element energized
    TESTED = "TESTED"                # differential applied and held
    UNSET = "UNSET"                  # equalized and released


# element/slip geometry assumptions (in), per typical RTTS bottomhole assembly
ELEMENT_LENGTH_IN = 12.0
MIN_ENERGIZE_KLBF = 15.0       # minimum slack-off weight to energize the element
PRECOMP_PSI_PER_KLBF = 250.0   # element pre-compression from set-down weight
SLIP_GRIP_FACTOR = 3.2         # axial set weight -> radial grip -> axial hold


@dataclass
class PackerModel:
    packer_od_in: float
    packer_bore_in: float
    casing_id_in: float
    max_working_pressure_psi: float
    tensile_rating_lb: float

    # ---- element / holddown geometry -------------------------------------
    @property
    def element_bearing_area_in2(self) -> float:
        mean_d = 0.5 * (self.packer_od_in + self.casing_id_in)
        return math.pi * mean_d * ELEMENT_LENGTH_IN

    @property
    def packer_bore_area_in2(self) -> float:
        return math.pi / 4.0 * self.packer_bore_in ** 2

    @property
    def holddown_area_in2(self) -> float:
        # annular piston area exposed to below-packer pressure
        return math.pi / 4.0 * (self.packer_od_in ** 2 - self.packer_bore_in ** 2)

    # ---- integrity evaluation --------------------------------------------
    def evaluate(
        self,
        phase: PackerPhase,
        set_down_weight_lbf: float,
        differential_psi: float,
    ) -> dict:
        """differential_psi > 0 means pressure below packer exceeds above
        (tends to pump the tool up the hole)."""
        energized = phase in (PackerPhase.SET, PackerPhase.TESTED)
        set_klbf = set_down_weight_lbf / 1000.0
        abs_diff = abs(differential_psi)

        # A compression packing element is nearly incompressible: once energized
        # by adequate slack-off weight it is self-energizing — applied differential
        # transfers into element contact stress. Its rating is the published MWP.
        adequately_set = energized and set_klbf >= MIN_ENERGIZE_KLBF
        precompression_psi = PRECOMP_PSI_PER_KLBF * set_klbf if energized else 0.0
        contact_psi = (precompression_psi + abs_diff) if adequately_set else precompression_psi

        # Seal holds while the element is adequately set AND within its MWP rating.
        seal_capacity_psi = self.max_working_pressure_psi if adequately_set else precompression_psi
        seal_margin_psi = seal_capacity_psi - abs_diff
        sealing = energized and adequately_set and abs_diff <= self.max_working_pressure_psi

        # Axial hold: mechanical slips (set weight) + hydraulic holddown (below P)
        mech_hold_lbf = SLIP_GRIP_FACTOR * set_down_weight_lbf if energized else 0.0
        hydraulic_holddown_lbf = (
            max(differential_psi, 0.0) * self.holddown_area_in2 if energized else 0.0
        )
        slip_capacity_lbf = mech_hold_lbf + hydraulic_holddown_lbf

        # Upward pump force from below-packer pressure acting on the bore area
        upward_force_lbf = max(differential_psi, 0.0) * self.packer_bore_area_in2
        hold_margin_lbf = slip_capacity_lbf - upward_force_lbf
        holding = (not energized) or hold_margin_lbf >= 0.0

        return {
            "phase": phase.value,
            "energized": energized,
            "element_contact_psi": round(contact_psi, 1),
            "seal_capacity_psi": round(seal_capacity_psi, 1),
            "seal_margin_psi": round(seal_margin_psi, 1),
            "sealing": sealing,
            "slip_capacity_lbf": round(slip_capacity_lbf, 0),
            "hydraulic_holddown_lbf": round(hydraulic_holddown_lbf, 0),
            "upward_force_lbf": round(upward_force_lbf, 0),
            "hold_margin_lbf": round(hold_margin_lbf, 0),
            "holding": holding,
            "pressure_utilization": round(abs_diff / self.max_working_pressure_psi, 3),
        }
