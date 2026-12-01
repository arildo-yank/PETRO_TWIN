import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ml.oil_prospectivity import build_volume  # noqa: E402


def test_volume_is_bounded_ranked_and_reproducible():
    first = build_volume(nx=12, ny=10, seed=9)
    second = build_volume(nx=12, ny=10, seed=9)
    assert first["grid"]["cell_count"] == 12 * 10 * first["grid"]["nz"]
    assert first["candidates"] == second["candidates"]
    scores = [c["score"] for c in first["candidates"]]
    assert scores == sorted(scores, reverse=True)
    assert all(0 <= c["score"] <= 100 for c in first["cells"])
    assert all(0 <= c["confidence"] <= 100 for c in first["cells"])


def test_candidates_include_auditable_factors():
    result = build_volume(nx=12, ny=10)
    assert result["candidates"]
    assert set(result["weights"]) == set(result["candidates"][0]["factors"])
    assert "Screening" in result["disclaimer"]
