"""
Copilot orchestration graph.

A minimal LangGraph-style StateGraph (add_node / add_edge / compile / invoke)
wiring a multi-node agent:

    perceive -> safety_gate -> retrieve -> reason -> END

* perceive     : pull a compact situational summary from the twin
* safety_gate  : deterministic pre-pass that flags critical envelope breaches
                 before any LLM call (defense-in-depth for a critical system)
* retrieve     : RAG — fetch relevant RTTS knowledge from the vector store
* reason       : the tool-use Copilot (DeepSeek / Claude / Ollama, or offline)

The in-house StateGraph mirrors the LangGraph API so the same node functions
would drop into `langgraph.graph.StateGraph` unchanged.
"""
from __future__ import annotations

from typing import Callable

from .llm import Copilot

try:
    from .rag import KnowledgeBase
except Exception:  # pragma: no cover - RAG deps optional
    KnowledgeBase = None

END = "__end__"


class StateGraph:
    def __init__(self):
        self._nodes: dict[str, Callable[[dict], dict]] = {}
        self._edges: dict[str, str] = {}
        self._entry: str | None = None

    def add_node(self, name: str, fn: Callable[[dict], dict]):
        self._nodes[name] = fn

    def add_edge(self, src: str, dst: str):
        self._edges[src] = dst

    def set_entry_point(self, name: str):
        self._entry = name

    def invoke(self, state: dict) -> dict:
        node = self._entry
        while node and node != END:
            state = self._nodes[node](state)
            node = self._edges.get(node, END)
        return state


class CopilotGraph:
    def __init__(self, engine):
        self.engine = engine
        self.copilot = Copilot(engine)
        try:
            self.kb = KnowledgeBase() if KnowledgeBase else None
        except Exception:  # never let RAG setup break the Copilot
            self.kb = None
        self.graph = self._build()

    @property
    def mode(self) -> str:
        return self.copilot.mode

    @property
    def rag_backend(self) -> str | None:
        return self.kb.backend if self.kb else None

    def _build(self) -> StateGraph:
        g = StateGraph()
        g.add_node("perceive", self._perceive)
        g.add_node("safety_gate", self._safety_gate)
        g.add_node("retrieve", self._retrieve)
        g.add_node("reason", self._reason)
        g.set_entry_point("perceive")
        g.add_edge("perceive", "safety_gate")
        g.add_edge("safety_gate", "retrieve")
        g.add_edge("retrieve", "reason")
        g.add_edge("reason", END)
        return g

    # ---- nodes -----------------------------------------------------------
    def _perceive(self, state: dict) -> dict:
        snap = self.engine.latest()
        state["phase"] = snap["phase"]
        state["critical_alarms"] = [a for a in snap["alarms"] if a["level"] == "critical"]
        return state

    def _safety_gate(self, state: dict) -> dict:
        # deterministic critical-breach banner, independent of the LLM
        state["safety_banner"] = None
        if state["critical_alarms"]:
            codes = ", ".join(a["code"] for a in state["critical_alarms"])
            state["safety_banner"] = f"CRITICAL ENVELOPE BREACH: {codes}"
        return state

    def _retrieve(self, state: dict) -> dict:
        state["rag_context"] = ""
        state["rag_sources"] = []
        if self.kb:
            context, sources = self.kb.context_block(state["question"], k=3)
            state["rag_context"] = context
            state["rag_sources"] = sources
        # augment with operational episodic memory (similar past episodes)
        try:
            from .memory_integration import get_memory
            mem_block = get_memory().format_for_agents(self.engine.latest())
            if mem_block:
                state["rag_context"] = (state["rag_context"] + "\n\n" + mem_block).strip()
        except Exception:
            pass
        return state

    def _reason(self, state: dict) -> dict:
        client = state.get("client") or self.copilot
        result = client.ask(state["question"], context=state.get("rag_context", ""))
        state.update(result)
        return state

    # ---- public ----------------------------------------------------------
    def ask(self, question: str, client: Copilot | None = None) -> dict:
        out = self.graph.invoke({"question": question, "client": client})
        return {
            "answer": out.get("answer", ""),
            "mode": out.get("mode", self.mode),
            "tools_used": out.get("tools_used", []),
            "rag_sources": out.get("rag_sources", []),
            "rag_backend": self.rag_backend,
            "safety_banner": out.get("safety_banner"),
            "note": out.get("note"),
        }
