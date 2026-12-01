"""
YANKCO packer catalog data for the portfolio simulator.

These are engineering guideline ratings used by the digital twin to bound the
physics simulation (envelope / alarm limits). Values are in field units.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict


@dataclass(frozen=True)
class PackerSpec:
    """One YANKCO packer size row."""

    casing_size_in: float          # nominal casing OD (in)
    packer_od_in: float            # packer main body OD (in)
    packer_id_in: float            # through-bore ID (in)
    casing_weight: str             # nominal casing weight range (lb/ft)
    min_casing_id_in: float        # minimum casing drift/ID (in)
    max_casing_id_in: float        # maximum casing ID (in)
    length_in: float               # tool length (in)
    tensile_rating_lb: float       # tensile rating (lb)
    max_working_pressure_psi: float  # max working pressure (psi)

    @property
    def id_key(self) -> str:
        return f'{self.casing_size_in}in_{self.packer_od_in}od'

    def to_dict(self) -> dict:
        d = asdict(self)
        d["id_key"] = self.id_key
        return d


# Subset covering common casing sizes. Enough to
# drive size-aware physics and demonstrate envelope-aware alarming.
RTTS_CATALOG: list[PackerSpec] = [
    PackerSpec(2.375, 1.81, 0.60, "4.6",        1.930, 2.029,  35.45,  28_700, 10_000),
    PackerSpec(2.875, 2.22, 0.75, "6.5",        2.372, 2.493,  28.44,  38_300, 10_000),
    PackerSpec(3.5,   2.93, 0.62, "5.7",        3.150, 3.197,  32.53,  63_800, 10_000),
    PackerSpec(3.5,   2.70, 0.62, "9.2-10.2",   2.842, 3.037,  32.53,  63_800, 10_000),
    PackerSpec(4.0,   3.18, 1.12, "9.5-11.6",   3.350, 3.599,  52.68,  73_959, 10_000),
    PackerSpec(4.5,   3.89, 1.80, "9.5",        3.941, 4.154,  51.85,  77_077, 10_000),
    PackerSpec(4.5,   3.55, 1.50, "15.1-17.1",  3.657, 3.903,  49.27, 107_059, 10_000),
    PackerSpec(5.0,   4.25, 1.80, "11.5-13",    4.430, 4.560,  48.10,  84_649, 10_000),
    PackerSpec(5.5,   4.55, 1.90, "13-20",      4.694, 5.102,  48.61, 142_344, 10_000),
    PackerSpec(7.0,   5.65, 2.38, "17-38",      5.799, 6.551,  54.22, 160_810, 10_000),
    PackerSpec(9.625, 8.25, 3.75, "36-53.5",    8.403, 9.049,  94.12, 379_267,  7_500),
    PackerSpec(13.375, 11.94, 3.75, "54.5-72", 12.203, 12.783, 132.29, 651_300,  5_000),
]

DEFAULT_SPEC_KEY = "7.0in_5.65od"


def catalog() -> list[dict]:
    return [s.to_dict() for s in RTTS_CATALOG]


def get_spec(id_key: str | None = None) -> PackerSpec:
    key = id_key or DEFAULT_SPEC_KEY
    for spec in RTTS_CATALOG:
        if spec.id_key == key:
            return spec
    raise KeyError(f"Unknown YANKCO spec: {key}")
