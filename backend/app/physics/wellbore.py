"""
Wellbore / fluid model — hydrostatics and geothermal temperature.

All field units:
  depth        ft (measured == true vertical here; vertical well assumed)
  mud weight   ppg (pounds per gallon)
  pressure     psi
  temperature  degF

Key relations:
  Hydrostatic pressure gradient:  0.052 * MW[ppg]  (psi/ft)   [industry constant]
  Geothermal:  T(z) = T_surface + gradient * z
"""
from __future__ import annotations

from dataclasses import dataclass

HYDROSTATIC_CONST = 0.052  # psi/ft per ppg


@dataclass
class Wellbore:
    tvd_ft: float = 9_500.0            # packer setting depth
    mud_weight_ppg: float = 9.2        # completion fluid density
    surface_temp_f: float = 80.0       # ambient surface temperature
    geo_gradient_f_per_100ft: float = 1.3  # geothermal gradient

    def hydrostatic_psi(self, depth_ft: float, mud_weight_ppg: float | None = None) -> float:
        mw = self.mud_weight_ppg if mud_weight_ppg is None else mud_weight_ppg
        return HYDROSTATIC_CONST * mw * depth_ft

    def static_temp_f(self, depth_ft: float) -> float:
        return self.surface_temp_f + self.geo_gradient_f_per_100ft * depth_ft / 100.0

    @property
    def bottomhole_static_temp_f(self) -> float:
        return self.static_temp_f(self.tvd_ft)

    @property
    def hydrostatic_at_packer_psi(self) -> float:
        return self.hydrostatic_psi(self.tvd_ft)
