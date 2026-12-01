"""
Tubing-string mechanics — Lubinski four-effect length/force model.

Reference:
  Lubinski, A., Althouse, W.S., Logan, J.L. (1962), "Helical Buckling of Tubing
  Sealed in Packers", JPT. Hammerlindl, D.J. (1980) practical formulations.

When downhole pressure and temperature change relative to the packer-set
("reference") condition, a tubing string sealed in a packer changes length via
four superposed effects. If the packer anchors the tubing (RTTS holds slips in
both directions once set), the restrained length change is reacted as an axial
force on the packer.

Sign convention:
  +ΔL  = tubing elongates (tends to move down / push into packer)
  +F   = tension in the tubing at the packer

Units: length in, force lbf, pressure psi, temperature degF.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

E_STEEL = 30.0e6          # Young's modulus, psi
POISSON = 0.30            # Poisson ratio, steel
ALPHA_STEEL = 6.9e-6      # thermal expansion coeff, 1/degF


def area(d_in: float) -> float:
    return math.pi / 4.0 * d_in * d_in


@dataclass
class TubingString:
    length_ft: float = 9_500.0        # set depth ~ tubing length
    od_in: float = 2.875              # tubing OD
    id_in: float = 2.441              # tubing ID
    weight_lb_per_ft: float = 6.5     # nominal tubing weight in air
    packer_bore_in: float = 2.38      # packer seal-bore diameter
    casing_id_in: float = 6.366       # casing drift for buckling clearance

    # ---- derived geometry -------------------------------------------------
    @property
    def a_i(self) -> float:
        return area(self.id_in)

    @property
    def a_o(self) -> float:
        return area(self.od_in)

    @property
    def a_p(self) -> float:
        return area(self.packer_bore_in)

    @property
    def a_s(self) -> float:               # steel cross-section
        return self.a_o - self.a_i

    @property
    def moment_of_inertia(self) -> float:  # in^4
        return math.pi / 64.0 * (self.od_in ** 4 - self.id_in ** 4)

    @property
    def radial_clearance_in(self) -> float:
        return max((self.casing_id_in - self.od_in) / 2.0, 1e-3)

    @property
    def length_in(self) -> float:
        return self.length_ft * 12.0

    def eff_weight_lb_per_in(self, mud_ppg: float) -> float:
        """Effective (buoyed) weight of tubing + contained fluid, per inch."""
        # buoyancy factor on steel + fluid column weight inside the tubing
        buoy = 1.0 - mud_ppg / 65.4          # 65.4 ppg ~ steel density
        w_steel = self.weight_lb_per_ft * buoy
        # contained fluid weight per ft: 0.052*ppg gives psi/ft; * area(in^2) -> lb/ft
        w_fluid = 0.052 * mud_ppg * self.a_i
        return max((w_steel + w_fluid) / 12.0, 1e-4)

    # ---- Lubinski effects (all relative to the reference/set condition) ----
    def compute(
        self,
        d_pi_surface: float,
        d_pi_packer: float,
        d_po_surface: float,
        d_po_packer: float,
        d_temp_avg: float,
        mud_ppg: float,
        anchored: bool = True,
    ) -> dict:
        """Return the four length-change effects (in) and reacted force (lbf).

        d_p*_* are pressure *changes* vs the set condition. d_temp_avg is the
        average tubing temperature change vs set.
        """
        L = self.length_in
        Ai, Ao, Ap, As = self.a_i, self.a_o, self.a_p, self.a_s

        d_pi_avg = 0.5 * (d_pi_surface + d_pi_packer)
        d_po_avg = 0.5 * (d_po_surface + d_po_packer)

        # (1) Piston effect — pressure acting on area mismatch at the seal bore
        f_a = (Ap - Ai) * d_pi_packer - (Ap - Ao) * d_po_packer  # lbf, compression +
        dl_piston = -(f_a * L) / (E_STEEL * As)

        # (2) Buckling effect — helical buckling below the neutral point
        f_fict = Ap * (d_pi_packer - d_po_packer)                 # fictitious force
        if f_fict > 0.0:
            r = self.radial_clearance_in
            we = self.eff_weight_lb_per_in(mud_ppg)
            dl_buckling = -(r * r * f_fict * f_fict) / (
                8.0 * E_STEEL * self.moment_of_inertia * we
            )
        else:
            dl_buckling = 0.0

        # (3) Ballooning effect — radial pressure swells/necks the pipe
        R2 = (self.od_in / self.id_in) ** 2
        dl_balloon = -(2.0 * POISSON * L) / (E_STEEL * (R2 - 1.0)) * (
            d_pi_avg - R2 * d_po_avg
        )

        # (4) Temperature effect
        dl_temp = ALPHA_STEEL * L * d_temp_avg

        dl_total_free = dl_piston + dl_buckling + dl_balloon + dl_temp

        # If anchored, the length change is restrained -> axial force on packer.
        packer_force = 0.0
        if anchored:
            # force to null the free axial (Hooke) movement; buckling is a
            # geometric shortening and is only partially force-reacted, so we
            # react the piston + ballooning + temperature components.
            dl_reacted = dl_piston + dl_balloon + dl_temp
            packer_force = -(dl_reacted / L) * E_STEEL * As  # tension +

        return {
            "dl_piston_in": dl_piston,
            "dl_buckling_in": dl_buckling,
            "dl_ballooning_in": dl_balloon,
            "dl_temperature_in": dl_temp,
            "dl_total_free_in": dl_total_free,
            "piston_force_lbf": f_a,
            "fictitious_force_lbf": f_fict,
            "packer_axial_force_lbf": packer_force,
            "neutral_point_ft": self._neutral_point_ft(f_fict, mud_ppg),
        }

    def _neutral_point_ft(self, f_fict: float, mud_ppg: float) -> float:
        """Distance of the buckling neutral point above the packer (ft)."""
        if f_fict <= 0.0:
            return 0.0
        we = self.eff_weight_lb_per_in(mud_ppg) * 12.0  # lb/ft
        return min(f_fict / we, self.length_ft)
