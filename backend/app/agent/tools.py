"""
Agent tools — the functions the AI Copilot can call to inspect and reason about
the live digital twin. Each tool is a thin, typed query over the simulation
snapshot, exposed with an Anthropic tool-use JSON schema.
"""
from __future__ import annotations

from typing import Any


class TwinTools:
    def __init__(self, engine):
        self.engine = engine

    # ---- tool implementations -------------------------------------------
    def get_telemetry(self) -> dict[str, Any]:
        """Full latest telemetry snapshot from the twin."""
        return self.engine.latest()

    def check_envelope(self) -> dict[str, Any]:
        """Compare live loads against the RTTS published ratings."""
        s = self.engine.latest()
        spec = s["spec"]
        diff = abs(s["downhole"]["differential_psi"])
        axial = abs(s["tubing"]["packer_axial_force_lbf"])
        return {
            "differential_psi": diff,
            "max_working_pressure_psi": spec["max_working_pressure_psi"],
            "pressure_utilization_pct": round(diff / spec["max_working_pressure_psi"] * 100, 1),
            "packer_axial_force_lbf": axial,
            "tensile_rating_lb": spec["tensile_rating_lb"],
            "axial_utilization_pct": round(axial / spec["tensile_rating_lb"] * 100, 1),
            "within_envelope": diff <= spec["max_working_pressure_psi"]
            and axial <= spec["tensile_rating_lb"],
        }

    def get_alarms(self) -> dict[str, Any]:
        """Active alarms on the twin."""
        return {"alarms": self.engine.latest()["alarms"]}

    def get_packer_integrity(self) -> dict[str, Any]:
        """Packer seal + hold integrity metrics."""
        s = self.engine.latest()
        return {"phase": s["phase"], "packer": s["packer"], "tubing_effects": s["tubing"]}

    # ---- dispatch --------------------------------------------------------
    def call(self, name: str, _args: dict | None = None) -> dict[str, Any]:
        fn = {
            "get_telemetry": self.get_telemetry,
            "check_envelope": self.check_envelope,
            "get_alarms": self.get_alarms,
            "get_packer_integrity": self.get_packer_integrity,
        }.get(name)
        if fn is None:
            return {"error": f"unknown tool {name}"}
        return fn()


ANTHROPIC_TOOLS = [
    {
        "name": "get_telemetry",
        "description": "Get the full latest telemetry snapshot from the RTTS packer "
                       "digital twin: phase, surface, downhole, packer, tubing, alarms.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "check_envelope",
        "description": "Compare live differential pressure and packer axial load "
                       "against the RTTS published max working pressure and tensile "
                       "rating. Returns utilization percentages and a pass/fail.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_alarms",
        "description": "List active alarms (critical/warning/info) on the twin.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_packer_integrity",
        "description": "Get packer seal margin, hold margin, and the Lubinski tubing "
                       "length-change / axial-force effects.",
        "input_schema": {"type": "object", "properties": {}},
    },
]
