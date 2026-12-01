"""
Wiring of the operational episodic memory into the PETRO TWIN ecosystem.

Recorders turn live events (AI Guardian takeover/return, SET, pressure test,
anomaly, operator intervention) into Episodes; retrievers pull similar past
episodes back for the Copilot and the AI Council to reason with. A process-wide
singleton (`get_memory()`) is shared by the engine, the agents and the API —
matching the "one global twin" design already in the codebase.
"""
from __future__ import annotations

from typing import Any

from .episode_memory import Episode, EpisodeMemory


def _state(snap: dict) -> dict:
    """Extract the domain state features from a live snapshot."""
    dh = snap.get("downhole", {})
    env = snap.get("envelope", {})
    mwp = env.get("max_working_pressure_psi", 10000) or 10000
    diff = abs(dh.get("differential_psi", 0.0))
    return {
        "t": snap.get("t", 0.0),
        "phase": snap.get("phase", "UNKNOWN"),
        "spec_id": snap.get("spec", {}).get("id_key", "UNKNOWN"),
        "differential_psi": diff,
        "tubing_pressure_psi": dh.get("tubing_pressure_psi", 0.0),
        "temp_f": dh.get("tubing_temp_avg_f", 0.0),
        "axial_lbf": abs(snap.get("tubing", {}).get("packer_axial_force_lbf", 0.0)),
        "util_pct": round(diff / mwp * 100, 1),
    }


class MemoryIntegration:
    def __init__(self, path: str | None = None):
        self.memory = EpisodeMemory(path)

    # ---- recorders -------------------------------------------------------
    def record_takeover(self, snap: dict, reason: str, target_psi: float) -> Episode:
        return self.memory.record({
            **_state(snap), "type": "TAKEOVER",
            "action": "bleed", "action_value": target_psi, "reason": reason,
            "agent": "AI_GUARDIAN", "outcome": "PENDING", "score": 0.5,
            "notes": f"Guardian engaged at {_state(snap)['util_pct']:.0f}% MWP",
            "tags": ["takeover", "ai_guardian", "critical"],
            "context": {"target_psi": target_psi},
        })

    def record_return(self, snap: dict, reason: str, duration: float = 0.0) -> Episode:
        return self.memory.record({
            **_state(snap), "type": "RETURN",
            "action": "return_control", "reason": reason, "agent": "AI_GUARDIAN",
            "outcome": "SUCCESS", "score": 1.0, "duration": duration,
            "notes": "Envelope restored, control returned to operator.",
            "tags": ["return", "control_transfer"],
        })

    def record_set_packer(self, snap: dict) -> Episode:
        st = _state(snap)
        pk = snap.get("packer", {})
        sealing = pk.get("sealing", False)
        return self.memory.record({
            **st, "type": "SET_PACKER",
            "action": "set", "action_value": snap.get("surface", {}).get("set_down_weight_klbf", 0.0),
            "reason": "Packer set sequence completed", "agent": "HUMAN",
            "outcome": "SUCCESS" if sealing else "PARTIAL",
            "score": 1.0 if sealing else 0.6,
            "notes": f"Seal margin {pk.get('seal_margin_psi', 0):.0f} psi",
            "tags": ["packer", "set", "sealing" if sealing else "no_seal"],
            "context": {"seal_margin_psi": pk.get("seal_margin_psi", 0)},
        })

    def record_pressure_test(self, snap: dict, result: dict | None = None) -> Episode:
        st = _state(snap)
        result = result or {}
        passed = result.get("pass")
        outcome = "PENDING" if passed is None else ("SUCCESS" if passed else "FAILURE")
        return self.memory.record({
            **st, "type": "PRESSURE_TEST",
            "action": "pressure_test", "action_value": result.get("target", st["differential_psi"]),
            "reason": "Pressure test", "agent": "HUMAN",
            "outcome": outcome, "score": 1.0 if passed else (0.0 if passed is False else 0.5),
            "notes": result.get("notes", ""),
            "duration": result.get("duration", 0.0),
            "tags": ["pressure_test", "test"],
            "context": {k: result.get(k) for k in ("decay", "seal_margin") if k in result},
        })

    def record_anomaly(self, snap: dict, alarm: dict) -> Episode:
        st = _state(snap)
        return self.memory.record({
            **st, "type": "ANOMALY",
            "action": "alert", "reason": alarm.get("msg", "Anomaly"), "agent": "AI_GUARDIAN",
            "outcome": "PENDING", "score": 0.4,
            "notes": alarm.get("code", ""),
            "tags": ["anomaly", alarm.get("level", "warning")],
            "context": {"code": alarm.get("code")},
        })

    def record_intervention(self, snap: dict, action: str, value: float, agent: str = "HUMAN",
                            notes: str = "") -> Episode:
        return self.memory.record({
            **_state(snap), "type": "INTERVENTION",
            "action": action, "action_value": value, "reason": "Operator intervention",
            "agent": agent, "outcome": "PENDING", "score": 0.5,
            "notes": notes,
            "tags": ["intervention", agent.lower()],
        })

    # ---- retrievers ------------------------------------------------------
    def relevant(self, snap: dict, query_type: str | None = None, n: int = 5) -> dict:
        st = _state(snap)
        prob = self._success_probability(st)
        q = {**st, "type": query_type}
        eps = self.memory.similar(q, n)
        if not eps:
            return {"has_experience": False, "episodes": [], "success_probability": prob,
                    "recommendation": "No comparable operational history yet — proceed on current physics."}
        succ = [e for e in eps if e.outcome == "SUCCESS"]
        fail = [e for e in eps if e.outcome == "FAILURE"]
        return {
            "has_experience": True,
            "episodes": [self._brief(e) for e in eps],
            "n_success": len(succ), "n_failure": len(fail),
            "success_probability": prob,
            "recommendation": self._recommend(succ, fail, len(eps), prob),
        }

    @staticmethod
    def _success_probability(state: dict) -> float | None:
        """Learned P(SUCCESS | state) from the trained episode model, if available."""
        try:
            from ..ml.episode_trainer import SuccessModel
            return SuccessModel.load().predict(state)
        except Exception:
            return None

    @staticmethod
    def _brief(e: Episode) -> dict:
        return {"id": e.id, "type": e.type, "outcome": e.outcome, "score": e.score,
                "action": e.action, "reason": e.reason, "agent": e.agent,
                "differential_psi": e.differential_psi, "util_pct": e.util_pct,
                "phase": e.phase, "notes": e.notes, "t": e.t}

    @staticmethod
    def _recommend(succ: list, fail: list, total: int, prob: float | None = None) -> str:
        pfx = f"Model P(success)={prob*100:.0f}%. " if prob is not None else ""
        if total == 0:
            return pfx + "No prior experience; proceed with caution."
        rate = len(succ) / total
        if len(succ) > len(fail) and rate > 0.75:
            return (pfx + f"{len(succ)} similar successes on record ({rate*100:.0f}%). "
                    "History supports proceeding with the planned action.")
        if len(fail) >= len(succ) and fail:
            return (pfx + f"⚠ {len(fail)} similar FAILURES on record. "
                    "Review parameters against past failures before proceeding.")
        return (pfx + f"{len(succ)} successes / {len(fail)} failures on similar states "
                f"({rate*100:.0f}%). Proceed with margin monitoring.")

    def format_for_agents(self, snap: dict, query_type: str | None = None) -> str:
        """Compact natural-language block for injection into Copilot / Council prompts."""
        r = self.relevant(snap, query_type, n=3)
        if not r["has_experience"]:
            return ""
        lines = [f"Operational memory — {len(r['episodes'])} similar past episodes "
                 f"({r['n_success']} success, {r['n_failure']} failure):"]
        for e in r["episodes"]:
            icon = "✓" if e["outcome"] == "SUCCESS" else ("✗" if e["outcome"] == "FAILURE" else "•")
            lines.append(f"  {icon} {e['type']} @ {e['util_pct']:.0f}% MWP — {e['action']} "
                         f"({e['agent']}); {e['reason'][:60]}")
        lines.append(f"Memory-based note: {r['recommendation']}")
        return "\n".join(lines)


# ---- process-wide singleton ---------------------------------------------
_MEMORY: MemoryIntegration | None = None


def get_memory() -> MemoryIntegration:
    global _MEMORY
    if _MEMORY is None:
        _MEMORY = MemoryIntegration()
    return _MEMORY
