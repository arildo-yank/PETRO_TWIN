"""RAG + agent-graph tests. Run: python -m pytest backend/tests -q (from repo root),
or `cd backend && ../<venv>/bin/python -m pytest tests -q`.

These exercise the zero-dependency fallback path (hashing embedder + in-memory
store), so they run without Ollama or Postgres."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# force the fallback path regardless of local env
os.environ.pop("OLLAMA_BASE_URL", None)
os.environ.pop("PGVECTOR_DSN", None)
os.environ.pop("DATABASE_URL", None)

from app.agent.rag import KnowledgeBase  # noqa: E402
from app.agent.graph import CopilotGraph  # noqa: E402
from app.physics.engine import SimulationEngine  # noqa: E402


def test_kb_builds_with_fallback():
    kb = KnowledgeBase()
    assert kb.backend == "memory+hashing"
    assert kb.n_chunks >= 15


def test_procedural_recall_at_3():
    kb = KnowledgeBase()
    cases = {
        "How do I set the RTTS packer?": "proc.set_sequence",
        "Why is the tubing buckling?": "proc.lubinski",
        "Can I unset the packer under pressure?": "proc.equalize",
        "how does cold fluid injection affect the tubing?": "proc.temperature",
        "what resists the tool pumping up the hole?": "proc.holddown",
        "why is my seal margin low?": "proc.seal",
    }
    hits = sum(exp in [h["id"] for h in kb.retrieve(q, 3)] for q, exp in cases.items())
    assert hits >= 5, f"weak recall@3: {hits}/{len(cases)}"


def test_scores_sorted_descending():
    kb = KnowledgeBase()
    scores = [h["score"] for h in kb.retrieve("packer setting sequence", 5)]
    assert scores == sorted(scores, reverse=True)


def test_graph_has_retrieve_node_and_sources():
    graph = CopilotGraph(SimulationEngine())
    assert "retrieve" in graph.graph._nodes
    # offline reasoner (no LLM keys) still returns a full envelope incl. RAG sources
    out = graph.ask("How do I set the packer safely?")
    assert out["rag_backend"] == "memory+hashing"
    assert len(out["rag_sources"]) == 3
    assert all("source" in s and "score" in s for s in out["rag_sources"])
