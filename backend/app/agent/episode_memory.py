"""
Operational episodic memory — adapted from the AGI3 OraculoML pattern.

Where the Copilot / Council / AI Guardian are otherwise *stateless* (they reason
only over the current snapshot), this gives the twin a persistent memory of what
has happened before: every guardian takeover, pressure test, packer set, anomaly
and operator intervention is written as an Episode to a JSONL log, and similar
past episodes can be retrieved to inform new decisions and to learn success rates.

Pure-stdlib (no numpy/faiss) so it adds no dependencies and can't break the app.
Similarity is a weighted feature match over the *drilling* domain (episode type,
packer spec, differential pressure, envelope utilisation, phase) — the trading
version's price/embedding features re-grounded for the RTTS twin.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

EPISODE_TYPES = ("TAKEOVER", "RETURN", "SET_PACKER", "PRESSURE_TEST", "ANOMALY", "INTERVENTION")


@dataclass
class Episode:
    """One recorded operational event on the twin."""
    id: str
    t: float                    # simulation time (s)
    wall: float                 # wall-clock epoch
    type: str                   # one of EPISODE_TYPES

    # state at the moment of the episode
    phase: str = "UNKNOWN"
    spec_id: str = "UNKNOWN"    # packer spec (domain categorical, not "formation")
    differential_psi: float = 0.0
    tubing_pressure_psi: float = 0.0
    temp_f: float = 0.0
    axial_lbf: float = 0.0
    util_pct: float = 0.0       # differential as % of MWP

    # action taken
    action: str = "none"
    action_value: float = 0.0
    reason: str = ""
    agent: str = "SYSTEM"       # AI_GUARDIAN | COPILOT | HUMAN | SYSTEM

    # outcome
    outcome: str = "PENDING"    # SUCCESS | PARTIAL | FAILURE | PENDING
    score: float = 0.5          # 0..1
    notes: str = ""

    duration: float = 0.0
    tags: list[str] = field(default_factory=list)
    context: dict[str, Any] = field(default_factory=dict)


class EpisodeMemory:
    """JSONL-backed episodic store with weighted-similarity retrieval."""

    def __init__(self, path: str | None = None):
        path = path or os.environ.get("EPISODE_MEMORY_PATH", "data/episodes/episodes.jsonl")
        self.file = Path(path)
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self._episodes: list[Episode] = []
        self._lock = threading.Lock()
        self._load()

    # ---- persistence -----------------------------------------------------
    def _load(self) -> None:
        if not self.file.exists():
            logger.info("episode memory: no log yet at %s", self.file)
            return
        try:
            with self.file.open() as f:
                for line in f:
                    line = line.strip()
                    if line:
                        self._episodes.append(Episode(**json.loads(line)))
            logger.info("episode memory: loaded %d episodes", len(self._episodes))
        except Exception as exc:  # never let a corrupt log break startup
            logger.error("episode memory: load failed: %s", exc)

    def _append(self, ep: Episode) -> None:
        try:
            with self.file.open("a") as f:
                f.write(json.dumps(asdict(ep)) + "\n")
        except Exception as exc:
            logger.error("episode memory: write failed: %s", exc)

    # ---- write -----------------------------------------------------------
    def record(self, data: dict) -> Episode:
        etype = data.get("type", "UNKNOWN")
        ep = Episode(
            id=f"{etype}_{int(time.time())}_{os.urandom(3).hex()}",
            t=float(data.get("t", 0.0)),
            wall=time.time(),
            type=etype,
            phase=data.get("phase", "UNKNOWN"),
            spec_id=data.get("spec_id", "UNKNOWN"),
            differential_psi=float(data.get("differential_psi", 0.0)),
            tubing_pressure_psi=float(data.get("tubing_pressure_psi", 0.0)),
            temp_f=float(data.get("temp_f", 0.0)),
            axial_lbf=float(data.get("axial_lbf", 0.0)),
            util_pct=float(data.get("util_pct", 0.0)),
            action=data.get("action", "none"),
            action_value=float(data.get("action_value", 0.0)),
            reason=data.get("reason", ""),
            agent=data.get("agent", "SYSTEM"),
            outcome=data.get("outcome", "PENDING"),
            score=float(data.get("score", 0.5)),
            notes=data.get("notes", ""),
            duration=float(data.get("duration", 0.0)),
            tags=list(data.get("tags", [])),
            context=dict(data.get("context", {})),
        )
        with self._lock:
            self._episodes.append(ep)
            self._append(ep)
        logger.info("episode recorded: %s (%s)", ep.id, ep.type)
        return ep

    def update_outcome(self, episode_id: str, outcome: str, score: float,
                       notes: str = "", duration: float = 0.0) -> None:
        """Close out a PENDING episode (e.g. a takeover that later resolved).
        Rewrites the JSONL so the persisted record reflects the final outcome."""
        with self._lock:
            for ep in self._episodes:
                if ep.id == episode_id:
                    ep.outcome, ep.score = outcome, float(score)
                    if notes:
                        ep.notes = notes
                    if duration:
                        ep.duration = duration
                    self._rewrite()
                    return

    def _rewrite(self) -> None:
        try:
            with self.file.open("w") as f:
                for ep in self._episodes:
                    f.write(json.dumps(asdict(ep)) + "\n")
        except Exception as exc:
            logger.error("episode memory: rewrite failed: %s", exc)

    # ---- retrieval -------------------------------------------------------
    def similar(self, query: dict, n: int = 5) -> list[Episode]:
        """Weighted-similarity retrieval. Query keys mirror the state fields."""
        with self._lock:
            episodes = list(self._episodes)
        if not episodes:
            return []
        scored: list[tuple[Episode, float]] = []
        q_diff = float(query.get("differential_psi", 0.0))
        q_util = float(query.get("util_pct", 0.0))
        for ep in episodes:
            s = 0.0
            w = 0.0
            if query.get("type") and ep.type == query["type"]:
                s += 2.0; w += 2.0
            if query.get("spec_id") and ep.spec_id == query["spec_id"]:
                s += 1.5; w += 1.5
            if query.get("phase") and ep.phase == query["phase"]:
                s += 0.8; w += 0.8
            if q_diff > 0 and ep.differential_psi > 0:
                s += 1.0 * max(0.0, 1 - abs(ep.differential_psi - q_diff) / max(q_diff, 1)); w += 1.0
            if q_util > 0 and ep.util_pct > 0:
                s += 0.7 * max(0.0, 1 - abs(ep.util_pct - q_util) / max(q_util, 1)); w += 0.7
            common = set(ep.tags) & set(query.get("tags", []))
            if common:
                s += 0.2 * len(common); w += 0.2 * len(common)
            if ep.outcome == "SUCCESS":
                s += 0.3; w += 0.3
            elif ep.outcome == "FAILURE":
                s -= 0.2; w += 0.2
            scored.append((ep, s / max(w, 1.0)))
        scored.sort(key=lambda x: x[1], reverse=True)
        return [ep for ep, _ in scored[:n]]

    # ---- analytics -------------------------------------------------------
    def all(self) -> list[Episode]:
        with self._lock:
            return list(self._episodes)

    def recent(self, limit: int = 20) -> list[Episode]:
        with self._lock:
            return list(self._episodes[-limit:])[::-1]

    def statistics(self) -> dict:
        eps = self.all()
        if not eps:
            return {"total": 0, "success_rate": 0.0, "types": {}, "outcomes": {}, "avg_score": 0.0}
        types: dict[str, int] = {}
        outcomes: dict[str, int] = {}
        for ep in eps:
            types[ep.type] = types.get(ep.type, 0) + 1
            outcomes[ep.outcome] = outcomes.get(ep.outcome, 0) + 1
        succ, fail = outcomes.get("SUCCESS", 0), outcomes.get("FAILURE", 0)
        return {
            "total": len(eps),
            "success_rate": round(succ / max(succ + fail, 1), 3),
            "types": types,
            "outcomes": outcomes,
            "avg_score": round(sum(e.score for e in eps) / len(eps), 3),
        }

    def success_patterns(self) -> dict:
        """Aggregate successful episodes into (type, spec) patterns with the mean
        conditions under which they succeeded — the seed for the ML calibrator."""
        succ = [e for e in self.all() if e.outcome == "SUCCESS"]
        if not succ:
            return {"patterns": [], "total_success": 0}
        groups: dict[str, dict] = {}
        for e in succ:
            k = f"{e.type}·{e.spec_id}"
            g = groups.setdefault(k, {"count": 0, "diff": 0.0, "util": 0.0, "axial": 0.0, "dur": 0.0})
            g["count"] += 1
            g["diff"] += e.differential_psi
            g["util"] += e.util_pct
            g["axial"] += e.axial_lbf
            g["dur"] += e.duration
        out = []
        for k, g in groups.items():
            c = g["count"]
            out.append({
                "name": k, "count": c,
                "avg_differential_psi": round(g["diff"] / c, 0),
                "avg_util_pct": round(g["util"] / c, 1),
                "avg_axial_lbf": round(g["axial"] / c, 0),
                "avg_duration_s": round(g["dur"] / c, 1),
            })
        out.sort(key=lambda p: p["count"], reverse=True)
        return {"patterns": out, "total_success": len(succ)}
