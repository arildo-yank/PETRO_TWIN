"""Copilot clients configured per request, with an offline default."""
from __future__ import annotations

import json
import os

from .tools import ANTHROPIC_TOOLS, TwinTools

OPENAI_ENDPOINTS = {
    "openai": "https://api.openai.com/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "openrouter": "https://openrouter.ai/api/v1",
}

SYSTEM_PROMPT = """You are the AI Copilot for a YANKCO packer digital twin \
used in a well-testing / squeeze-cementing control room. You reason about live \
downhole telemetry to help a completions engineer run the tool safely.

You have tools to read the twin. When asked about state, integrity, limits, or \
what to do next, CALL THE TOOLS FIRST, then answer grounded in the returned \
numbers. Be concise and specific: cite the actual psi / lbf / phase values.

Domain facts you must respect:
- The YANKCO packer is a mechanical hookwall packer: released by right-hand rotation of \
the J-slot, set by slacking off weight (energizes the element + slips).
- The element must be equalized before unsetting.
- Never recommend exceeding the published max working pressure or tensile rating.
- Differential > 0 means below-packer pressure exceeds above (pumps the tool up; \
hydraulic holddown resists it).

When you find a problem, state the specific risk and the corrective action \
(e.g. "increase slack-off weight", "bleed differential", "equalize before \
unsetting"). Lead with the answer."""


# OpenAI-style tool schema (DeepSeek) derived from the shared tool definitions.
OPENAI_TOOLS = [
    {"type": "function", "function": {
        "name": t["name"], "description": t["description"],
        "parameters": t["input_schema"],
    }} for t in ANTHROPIC_TOOLS
]


class Copilot:
    def __init__(self, engine, provider="offline", model="", api_key=""):
        self.tools = TwinTools(engine)
        self.mode = provider
        self._model = model
        self._client = None
        if provider == "offline":
            return
        if provider == "claude":
            import anthropic

            self._client = anthropic.Anthropic(
                api_key=api_key, base_url="https://api.anthropic.com",
                timeout=20, max_retries=0,
            )
            return

        from openai import OpenAI

        if provider == "compatible":
            base_url = os.environ.get("COPILOT_COMPATIBLE_BASE_URL", "").strip()
            if not base_url:
                raise ValueError("No OpenAI-compatible endpoint is configured on the server.")
        elif provider == "ollama":
            base_url = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1")
        else:
            base_url = OPENAI_ENDPOINTS[provider]
        self._client = OpenAI(
            api_key=api_key or "ollama", base_url=base_url,
            timeout=20, max_retries=0,
        )

    def close(self):
        if self._client is not None:
            self._client.close()

    # ---- public ----------------------------------------------------------
    def ask(self, question: str, context: str = "") -> dict:
        """`context` is optional RAG knowledge injected into the system prompt."""
        try:
            if self.mode not in ("offline", "claude"):
                return self._ask_openai_compatible(question, context)
            if self.mode == "claude":
                return self._ask_claude(question, context)
        except Exception:  # Keep provider responses and credentials out of app errors.
            fb = self._ask_offline(question)
            fb["note"] = f"{self.mode} unavailable; check the key and model. Used the offline reasoner."
            fb["mode"] = "offline"
            return fb
        return self._ask_offline(question)

    def _system(self, context: str) -> str:
        return f"{SYSTEM_PROMPT}\n\n{context}" if context else SYSTEM_PROMPT

    # ---- single-shot completion (no tools) — used by the multi-agent council -
    def complete(self, system: str, user: str, max_tokens: int = 700,
                 temperature: float = 0.35) -> str:
        """One system+user turn, no tool loop. Returns "" if no LLM is
        configured or the call fails, so the caller can fall back deterministically."""
        try:
            if self.mode not in ("offline", "claude"):
                resp = self._client.chat.completions.create(
                    model=self._model,
                    messages=[{"role": "system", "content": system},
                              {"role": "user", "content": user}],
                    max_tokens=max_tokens, temperature=temperature,
                )
                return resp.choices[0].message.content or ""
            if self.mode == "claude":
                resp = self._client.messages.create(
                    model=self._model, max_tokens=max_tokens,
                    system=system, messages=[{"role": "user", "content": user}],
                )
                return "".join(b.text for b in resp.content if b.type == "text")
        except Exception:
            return ""
        return ""

    # ---- OpenAI-compatible tool loop (DeepSeek + Ollama) -----------------
    def _ask_openai_compatible(self, question: str, context: str = "") -> dict:
        messages = [
            {"role": "system", "content": self._system(context)},
            {"role": "user", "content": question},
        ]
        trace: list[str] = []
        for _ in range(6):
            resp = self._client.chat.completions.create(
                model=self._model,
                messages=messages,
                tools=OPENAI_TOOLS,
                tool_choice="auto",
                max_tokens=1200,
                temperature=0.2,
            )
            msg = resp.choices[0].message
            if msg.tool_calls:
                messages.append({
                    "role": "assistant",
                    "content": msg.content or "",
                    "tool_calls": [{
                        "id": tc.id, "type": "function",
                        "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                    } for tc in msg.tool_calls],
                })
                for tc in msg.tool_calls:
                    trace.append(tc.function.name)
                    args = json.loads(tc.function.arguments or "{}")
                    out = self.tools.call(tc.function.name, args)
                    messages.append({
                        "role": "tool", "tool_call_id": tc.id,
                        "content": json.dumps(out),
                    })
                continue
            return {"mode": self.mode, "answer": msg.content or "", "tools_used": trace}
        return {"mode": self.mode, "answer": "Reasoning did not converge.", "tools_used": trace}

    # ---- Claude tool-use loop -------------------------------------------
    def _ask_claude(self, question: str, context: str = "") -> dict:
        messages = [{"role": "user", "content": question}]
        trace: list[str] = []
        for _ in range(6):
            resp = self._client.messages.create(
                model=self._model, max_tokens=1200,
                system=self._system(context),
                tools=ANTHROPIC_TOOLS, messages=messages,
            )
            if resp.stop_reason == "tool_use":
                messages.append({"role": "assistant", "content": resp.content})
                results = []
                for block in resp.content:
                    if block.type == "tool_use":
                        trace.append(block.name)
                        out = self.tools.call(block.name, block.input)
                        results.append({
                            "type": "tool_result", "tool_use_id": block.id,
                            "content": json.dumps(out),
                        })
                messages.append({"role": "user", "content": results})
                continue
            text = "".join(b.text for b in resp.content if b.type == "text")
            return {"mode": "claude", "answer": text, "tools_used": trace}
        return {"mode": "claude", "answer": "Reasoning did not converge.", "tools_used": trace}

    # ---- offline rule-based reasoner ------------------------------------
    def _ask_offline(self, question: str) -> dict:
        s = self.tools.get_telemetry()
        env = self.tools.check_envelope()
        pk = s["packer"]
        dh = s["downhole"]
        lines: list[str] = []
        lines.append(f"Phase: {s['phase']}. Differential {dh['differential_psi']:.0f} psi "
                     f"({env['pressure_utilization_pct']:.0f}% of "
                     f"{env['max_working_pressure_psi']:.0f} psi MWP).")
        crit = [a for a in s["alarms"] if a["level"] == "critical"]
        warn = [a for a in s["alarms"] if a["level"] == "warning"]
        if crit:
            lines.append("CRITICAL: " + "; ".join(a["msg"] for a in crit))
        if warn:
            lines.append("Warning: " + "; ".join(a["msg"] for a in warn))
        if pk["energized"]:
            lines.append(
                f"Packer {'SEALING' if pk['sealing'] else 'NOT SEALING'} "
                f"(seal margin {pk['seal_margin_psi']:.0f} psi), "
                f"{'HOLDING' if pk['holding'] else 'PUMP-UP RISK'} "
                f"(hold margin {pk['hold_margin_lbf']:.0f} lbf).")
            if not pk["sealing"]:
                lines.append("Action: increase slack-off weight to raise element "
                             "contact stress, or reduce differential.")
            if not pk["holding"]:
                lines.append("Action: bleed below-packer pressure — hydraulic "
                             "holddown + slips cannot resist the upward force.")
        else:
            lines.append("Packer not energized. To set: apply >=3 right-hand turns, "
                         "release J-slot, then slack off weight.")
        axial = abs(s["tubing"]["packer_axial_force_lbf"])
        lines.append(f"Tubing axial load on packer {axial:.0f} lbf "
                     f"({env['axial_utilization_pct']:.0f}% of tensile rating).")
        return {"mode": "offline", "answer": " ".join(lines),
                "tools_used": ["get_telemetry", "check_envelope"]}
