"""
Multi-agent advisory board for the YANKCO packer twin.

Where the Copilot (`graph.py`) is a *single* tool-using agent, the Council is a
panel of role-specialised agents that reason over the SAME live twin from
different lenses, each casts a vote (GO / CAUTION / HOLD) with a natural-language
justification, and a deterministic Chair synthesises the consensus.

This is the multi-agent AI idea with cross-validation and explainability made
real: instead of one black-box recommendation, the operator
sees four specialists disagree or agree and *why*, then a consensus verdict.

Design:
* One shared, deterministic situational brief is built once (telemetry + envelope
  + alarms) so every specialist reasons over identical facts.
* Each specialist gets a persona system prompt + the brief and returns strict
  JSON {vote, headline, rationale} in a single LLM call (no tool round-trips) —
  the four calls run in parallel.
* If no LLM is configured (offline) or a call/parse fails, that specialist falls
  back to a deterministic rule-based opinion, so the demo always produces a board.
* The Chair takes the worst-case vote (HOLD > CAUTION > GO) — a safety-first
  consensus — and writes the synthesised recommendation.
"""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor

from .llm import Copilot
from .tools import TwinTools

# Vote severity ordering — the Chair adopts the worst case (safety-first).
VOTE_RANK = {"GO": 0, "CAUTION": 1, "HOLD": 2}

SPECIALISTS = [
    {
        "id": "drilling",
        "name": "Drilling Engineer",
        "icon": "⚙️",
        "persona": (
            "You are the DRILLING / COMPLETIONS ENGINEER on the advisory board. "
            "Your lens is the mechanical operation of the RTTS packer: J-slot "
            "release, slack-off weight, element energisation, slip hold, and "
            "whether the tool is mechanically set and able to hold against the "
            "upward pump-up force. You care about set integrity and the next "
            "correct operational step, not economics."
        ),
    },
    {
        "id": "geology",
        "name": "Formation Geologist",
        "icon": "🪨",
        "persona": (
            "You are the FORMATION GEOLOGIST on the advisory board. Your lens is "
            "the seal against the formation: differential pressure across the "
            "element, seal capacity and margin, and whether the packer is holding "
            "hydraulic isolation. You flag when the differential threatens the "
            "seal or the formation, not the mechanics of setting."
        ),
    },
    {
        "id": "risk",
        "name": "Risk & Safety Officer",
        "icon": "🛡️",
        "persona": (
            "You are the RISK & SAFETY OFFICER on the advisory board — the most "
            "conservative voice. Your lens is the published envelope: max working "
            "pressure and tensile rating utilisation, active critical/warning "
            "alarms, and proximity to any limit. You veto (HOLD) any breach or "
            "near-breach. Never endorse exceeding a published rating."
        ),
    },
    {
        "id": "production",
        "name": "Production Engineer",
        "icon": "🛢️",
        "persona": (
            "You are the PRODUCTION ENGINEER on the advisory board. Your lens is "
            "well value and operational efficiency: is the job progressing toward "
            "a valid pressure test / productive completion, or is rig time being "
            "wasted? You push to keep moving when it is safe, and weigh the "
            "economic cost of stalling against the risk of pressing on."
        ),
    },
]

_JSON_RE = re.compile(r"\{.*\}", re.DOTALL)


class AdvisoryCouncil:
    def __init__(self, engine, copilot: Copilot | None = None):
        self.engine = engine
        self.copilot = copilot or Copilot(engine)
        self.tools = TwinTools(engine)

    @property
    def mode(self) -> str:
        return self.copilot.mode

    # ---- shared facts ----------------------------------------------------
    def _facts(self) -> dict:
        s = self.tools.get_telemetry()
        env = self.tools.check_envelope()
        pk = s["packer"]
        return {
            "phase": s["phase"],
            "energized": pk["energized"],
            "sealing": pk["sealing"],
            "holding": pk["holding"],
            "seal_margin_psi": pk["seal_margin_psi"],
            "hold_margin_lbf": pk["hold_margin_lbf"],
            "differential_psi": s["downhole"]["differential_psi"],
            "pressure_util_pct": env["pressure_utilization_pct"],
            "axial_util_pct": env["axial_utilization_pct"],
            "mwp_psi": env["max_working_pressure_psi"],
            "tensile_lb": env["tensile_rating_lb"],
            "within_envelope": env["within_envelope"],
            "critical": [a["msg"] for a in s["alarms"] if a["level"] == "critical"],
            "warnings": [a["msg"] for a in s["alarms"] if a["level"] == "warning"],
        }

    def _brief(self, f: dict) -> str:
        lines = [f"Phase: {f['phase']}."]
        if f["energized"]:
            lines.append(
                f"Packer IS SET (element energised): sealing={f['sealing']} "
                f"(seal margin {f['seal_margin_psi']:.0f} psi); holding={f['holding']} "
                f"(hold margin {f['hold_margin_lbf']:.0f} lbf)."
            )
        else:
            lines.append(
                "Packer is NOT SET (element not energised). Seal and hold are "
                "therefore not established, and no pressure test or seal-dependent "
                "operation can be validly run until the tool is set (release J-slot, "
                "slack off weight)."
            )
        lines += [
            f"Differential {f['differential_psi']:.0f} psi = "
            f"{f['pressure_util_pct']:.0f}% of {f['mwp_psi']:.0f} psi MWP.",
            f"Packer axial load = {f['axial_util_pct']:.0f}% of "
            f"{f['tensile_lb']:.0f} lbf tensile rating.",
            f"Within published envelope: {f['within_envelope']}.",
        ]
        if f["critical"]:
            lines.append("CRITICAL alarms: " + "; ".join(f["critical"]) + ".")
        if f["warnings"]:
            lines.append("Warnings: " + "; ".join(f["warnings"]) + ".")
        return "\n".join(lines)

    # ---- one specialist --------------------------------------------------
    def _opinion(self, sp: dict, brief: str, question: str | None, f: dict) -> dict:
        system = (
            sp["persona"]
            + "\n\nRules: never recommend exceeding the published max working "
            "pressure or tensile rating. GO means it is safe AND operationally "
            "appropriate to proceed with the action RIGHT NOW. If a precondition "
            "is missing (e.g. the packer is not set before a pressure test), that "
            "is NOT a GO — vote CAUTION and name the missing step, or HOLD if "
            "proceeding would be unsafe. A low differential alone does not make an "
            "action appropriate. Vote GO (proceed now), CAUTION (proceed only "
            "after a specific step/mitigation), or HOLD (stop / do not proceed). "
            "Reply with ONLY a JSON object, no prose:\n"
            '{"vote":"GO|CAUTION|HOLD","headline":"<= 8 words",'
            '"rationale":"1-2 sentences citing the actual psi/lbf/% numbers"}'
        )
        focus = (f"Question under deliberation: {question}\n\n" if question else "")
        user = f"{focus}Live twin brief:\n{brief}"

        raw = self.copilot.complete(system, user, max_tokens=300)
        parsed = self._parse(raw)
        if parsed:
            parsed["source"] = "llm"
        else:
            parsed = self._offline_opinion(sp, f)
            parsed["source"] = "offline"
        parsed["id"] = sp["id"]
        parsed["name"] = sp["name"]
        parsed["icon"] = sp["icon"]
        return parsed

    def _parse(self, raw: str) -> dict | None:
        if not raw:
            return None
        m = _JSON_RE.search(raw)
        if not m:
            return None
        try:
            d = json.loads(m.group(0))
        except Exception:
            return None
        vote = str(d.get("vote", "")).upper().strip()
        if vote not in VOTE_RANK:
            return None
        return {
            "vote": vote,
            "headline": str(d.get("headline", "")).strip()[:80] or vote.title(),
            "rationale": str(d.get("rationale", "")).strip()[:400],
        }

    # ---- deterministic fallback per role ---------------------------------
    def _offline_opinion(self, sp: dict, f: dict) -> dict:
        pu, au = f["pressure_util_pct"], f["axial_util_pct"]
        rid = sp["id"]

        if rid == "risk":
            if f["critical"] or pu >= 100 or au >= 100:
                return {"vote": "HOLD", "headline": "Envelope breached",
                        "rationale": f"Pressure at {pu:.0f}% MWP, axial at {au:.0f}% "
                        f"of rating{'; critical alarm active' if f['critical'] else ''}. "
                        "Do not proceed until back inside the published envelope."}
            if pu >= 75 or au >= 75 or f["warnings"]:
                return {"vote": "CAUTION", "headline": "Approaching a limit",
                        "rationale": f"Pressure {pu:.0f}% MWP, axial {au:.0f}% of rating. "
                        "Proceed only with margin monitoring; bleed if it climbs."}
            return {"vote": "GO", "headline": "Well inside envelope",
                    "rationale": f"Pressure {pu:.0f}% MWP, axial {au:.0f}% of rating — "
                    "comfortable margin to both published ratings."}

        if rid == "drilling":
            if not f["energized"]:
                return {"vote": "CAUTION", "headline": "Packer not set",
                        "rationale": "Element not energised. Apply ≥3 right-hand turns, "
                        "release the J-slot, then slack off weight to set before testing."}
            if not f["holding"]:
                return {"vote": "HOLD", "headline": "Pump-up risk",
                        "rationale": f"Hold margin {f['hold_margin_lbf']:.0f} lbf — slips + "
                        "hydraulic holddown cannot resist the upward force. Bleed "
                        "below-packer pressure before continuing."}
            return {"vote": "GO", "headline": "Set and holding",
                    "rationale": f"Element energised, hold margin {f['hold_margin_lbf']:.0f} "
                    "lbf. Mechanically sound to proceed with the test."}

        if rid == "geology":
            if f["energized"] and not f["sealing"]:
                return {"vote": "HOLD", "headline": "Not sealing",
                        "rationale": f"Seal margin {f['seal_margin_psi']:.0f} psi — no "
                        "hydraulic isolation. Increase slack-off weight or reduce "
                        "differential before relying on the seal."}
            if f["energized"] and f["seal_margin_psi"] < 500:
                return {"vote": "CAUTION", "headline": "Thin seal margin",
                        "rationale": f"Sealing but only {f['seal_margin_psi']:.0f} psi of "
                        "margin against the differential. Watch for seal loss under test."}
            if not f["energized"]:
                return {"vote": "CAUTION", "headline": "No seal yet",
                        "rationale": "Packer not energised, so no formation isolation. "
                        "Set the tool before evaluating the seal."}
            return {"vote": "GO", "headline": "Seal established",
                    "rationale": f"Seal margin {f['seal_margin_psi']:.0f} psi against "
                    f"{abs(f['differential_psi']):.0f} psi differential — isolation holding."}

        # production
        if f["critical"] or pu >= 100:
            return {"vote": "HOLD", "headline": "Value at risk",
                    "rationale": "An envelope breach risks tool damage and NPT that "
                    "dwarfs any time saved. Stabilise before pressing on."}
        if f["energized"] and f["sealing"] and f["within_envelope"]:
            return {"vote": "GO", "headline": "Progress the job",
                    "rationale": f"Set, sealing, {pu:.0f}% MWP — on track for a valid "
                    "pressure test. Keep moving to protect rig time."}
        return {"vote": "CAUTION", "headline": "Job stalled",
                "rationale": "Not yet set and sealing — every idle minute is rig cost. "
                "Complete the set sequence to reach a testable state."}

    # ---- Chair -----------------------------------------------------------
    def _chair(self, opinions: list[dict], f: dict, question: str | None) -> dict:
        consensus = max(opinions, key=lambda o: VOTE_RANK[o["vote"]])["vote"]
        tally = {v: sum(1 for o in opinions if o["vote"] == v) for v in VOTE_RANK}
        dissent = [o["name"] for o in opinions if o["vote"] != consensus]

        # Try an LLM synthesis; fall back to a deterministic one.
        summary = ""
        board = "\n".join(
            f"- {o['name']}: {o['vote']} — {o['headline']}. {o['rationale']}"
            for o in opinions
        )
        system = (
            "You are the CHAIR of an RTTS packer advisory board. Given the four "
            "specialists' votes and the safety-first consensus, write a 2-3 "
            "sentence decision brief for the operator: state the consensus, the "
            "single most important reason, and the concrete next action. Be "
            "specific with numbers. No preamble, no JSON."
        )
        user = (
            f"Consensus (worst-case rule): {consensus}. Tally: "
            f"{tally['GO']} GO / {tally['CAUTION']} CAUTION / {tally['HOLD']} HOLD.\n"
            f"{'Question: ' + question if question else ''}\n\nBoard:\n{board}"
        )
        summary = self.copilot.complete(system, user, max_tokens=260).strip()
        if not summary:
            verb = {"GO": "Cleared to proceed", "CAUTION": "Proceed with caution",
                    "HOLD": "Hold — do not proceed"}[consensus]
            drivers = [o for o in opinions if o["vote"] == consensus]
            reason = drivers[0]["rationale"] if drivers else ""
            summary = (
                f"{verb}. Board consensus {consensus} "
                f"({tally['GO']} GO / {tally['CAUTION']} CAUTION / {tally['HOLD']} HOLD). "
                f"{reason}"
            )
        return {
            "verdict": consensus,
            "tally": tally,
            "dissent": dissent,
            "summary": summary,
        }

    # ---- public ----------------------------------------------------------
    def deliberate(self, question: str | None = None) -> dict:
        f = self._facts()
        brief = self._brief(f)
        # inject operational memory — the board cites similar past episodes
        try:
            from .memory_integration import get_memory
            mem_block = get_memory().format_for_agents(self.engine.latest())
            if mem_block:
                brief = f"{brief}\n\n{mem_block}"
        except Exception:
            pass
        # The four specialists deliberate in parallel — independent I/O-bound calls.
        with ThreadPoolExecutor(max_workers=len(SPECIALISTS)) as ex:
            opinions = list(ex.map(
                lambda sp: self._opinion(sp, brief, question, f), SPECIALISTS
            ))
        # keep a stable board order
        order = {sp["id"]: i for i, sp in enumerate(SPECIALISTS)}
        opinions.sort(key=lambda o: order[o["id"]])
        consensus = self._chair(opinions, f, question)
        return {
            "mode": self.mode,
            "question": question,
            "brief": brief,
            "opinions": opinions,
            "consensus": consensus,
        }
