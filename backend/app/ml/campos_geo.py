"""
Campos Basin demo data loader + future-well drilling/geo simulator.

This keeps the portfolio demo honest: the AI Memory tab can load a small
operational dataset, show the formation model behind the future well, simulate
drilling response by layer, and call a deterministic "Geo" view for terrain /
subsurface relief without needing a new service.
"""
from __future__ import annotations

import csv
import io
import json
import math
from dataclasses import asdict
from pathlib import Path

from ..agent.episode_memory import EpisodeMemory

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "campos"
FORMATION_FILE = DATA_DIR / "formation_data_campos.csv"
EPISODES_FILE = DATA_DIR / "episodes_campos.csv"
DRILLING_FILE = DATA_DIR / "drilling_data_campos.csv"

# Persisted "active" uploaded dataset. Kept under data/episodes (a Docker volume)
# so a loaded dataset survives page refreshes AND backend restarts — it stays the
# active dataset until a new one is loaded. This is what makes the AI Memory /
# Drilling / Advisor views reproduce the user's data without re-uploading.
UPLOAD_STORE = Path(__file__).resolve().parents[2] / "data" / "episodes" / "campos_uploaded.json"
_UPLOADED: dict | None = None


def _load_uploaded() -> None:
    """Best-effort restore of the last-loaded dataset from disk at import."""
    global _UPLOADED
    try:
        if UPLOAD_STORE.exists():
            _UPLOADED = json.loads(UPLOAD_STORE.read_text())
    except Exception:
        _UPLOADED = None


def set_uploaded(formation_csv: str, episodes_csv: str | None = None,
                 drilling_csv: str | None = None) -> dict:
    """Make an uploaded dataset the active one and persist it until replaced."""
    global _UPLOADED
    _UPLOADED = {
        "dataset": "Uploaded future-well pack",
        "formations": parse_formations(formation_csv),
        "drilling_rows": parse_drilling_records(drilling_csv or ""),
        "episode_rows": len(parse_episode_records(episodes_csv or "")) if episodes_csv else 0,
    }
    try:
        UPLOAD_STORE.parent.mkdir(parents=True, exist_ok=True)
        UPLOAD_STORE.write_text(json.dumps(_UPLOADED))
    except Exception:
        pass
    return _UPLOADED


def clear_uploaded() -> None:
    """Drop the uploaded dataset and fall back to the bundled Campos pack."""
    global _UPLOADED
    _UPLOADED = None
    try:
        UPLOAD_STORE.unlink(missing_ok=True)
    except Exception:
        pass


def has_uploaded() -> bool:
    return bool(_UPLOADED and _UPLOADED.get("formations"))


def _active_formations() -> list[dict]:
    """Uploaded formations if a dataset is loaded, else the bundled Campos pack."""
    if has_uploaded():
        return _UPLOADED["formations"]  # type: ignore[index]
    return formations()


def _active_drilling() -> list[dict]:
    if _UPLOADED is not None:
        return _UPLOADED.get("drilling_rows", []) or []
    return parse_drilling_records(DRILLING_FILE.read_text()) if DRILLING_FILE.exists() else []


def _f(v, default=0.0) -> float:
    try:
        return float(v)
    except Exception:
        return default


def formations(path: Path = FORMATION_FILE) -> list[dict]:
    if not path.exists():
        return []
    with path.open() as f:
        return parse_formations(f.read())


def parse_formations(text: str) -> list[dict]:
    out: list[dict] = []
    for r in csv.DictReader(io.StringIO(text.strip())):
        item = {
            "formation_type": str(r.get("formation_type", "")),
            "formation_name": r.get("formation_name", "Unknown"),
            "depth_start": _f(r.get("depth_start")),
            "depth_end": _f(r.get("depth_end")),
            "porosity": _f(r.get("porosity")),
            "permeability": _f(r.get("permeability")),
            "pressure_gradient": _f(r.get("pressure_gradient")),
            "temperature_gradient": _f(r.get("temperature_gradient")),
            "water_saturation": _f(r.get("water_saturation")),
            "oil_saturation": _f(r.get("oil_saturation")),
            "gas_saturation": _f(r.get("gas_saturation")),
        }
        item["thickness"] = max(0.0, item["depth_end"] - item["depth_start"])
        item["reservoir_quality"] = round(
            item["porosity"] * 45.0
            + min(item["permeability"], 250.0) / 250.0 * 35.0
            + item["oil_saturation"] * 20.0,
            1,
        )
        out.append(item)
    return out


def _episode_records(path: Path = EPISODES_FILE) -> list[dict]:
    if not path.exists():
        return []
    with path.open() as f:
        return parse_episode_records(f.read())


def parse_episode_records(text: str) -> list[dict]:
    text = text.strip()
    if not text:
        return []
    return list(csv.DictReader(io.StringIO(text)))


def parse_drilling_records(text: str) -> list[dict]:
    """Parse uploaded drilling telemetry.

    Accepted aliases keep the uploader forgiving:
    depth/md/tvd, rop/rate_of_penetration, pressure/differential_psi,
    temperature/temp, risk/failure_risk, oil_index, formation.
    """
    text = text.strip()
    if not text:
        return []
    rows = []
    for r in csv.DictReader(io.StringIO(text)):
        depth = _f(r.get("depth", r.get("md", r.get("tvd", r.get("tvd_ft")))))
        pressure = _f(r.get("pressure", r.get("differential_psi", r.get("diff_psi"))))
        temp = _f(r.get("temperature", r.get("temp", r.get("temp_f"))))
        rop = _f(r.get("rop", r.get("rate_of_penetration", r.get("rop_ft_hr"))))
        risk = _f(r.get("risk", r.get("failure_risk", r.get("risk_pct"))))
        if risk > 1.0:
            risk /= 100.0
        rows.append({
            "depth": depth,
            "formation": r.get("formation", r.get("formation_name", "Uploaded")),
            "pressure": pressure,
            "temperature": temp,
            "rop": rop,
            "risk": max(0.0, min(1.0, risk)),
            "oil_index": _f(r.get("oil_index", r.get("reservoir_index"))),
            "wob": _f(r.get("wob", r.get("wob_klbf"))),
            "rpm": _f(r.get("rpm")),
            "torque": _f(r.get("torque", r.get("torque_klbf_ft"))),
        })
    return [r for r in rows if r["depth"] > 0]


def import_campos_episodes(memory: EpisodeMemory | None = None) -> dict:
    """Import the legacy Campos CSV into the current Episode schema."""
    return import_campos_episode_rows(_episode_records(), memory)


def import_campos_episode_rows(records: list[dict], memory: EpisodeMemory | None = None) -> dict:
    memory = memory or EpisodeMemory()
    before = len(memory.all())
    existing = {e.context.get("source_id") for e in memory.all()}
    imported = 0
    for i, r in enumerate(records, 1):
        source_id = r.get("id")
        if not source_id:
            source_id = f"uploaded_row_{i}_{r.get('type', 'UNKNOWN')}_{r.get('timestamp', '')}"
        if source_id in existing:
            continue
        pressure = _f(r.get("pressure"))
        memory.record({
            "t": _f(r.get("timestamp")),
            "type": r.get("type", "UNKNOWN"),
            "phase": r.get("phase", "UNKNOWN"),
            "spec_id": f"CAMPOS_{r.get('formation_type', 'UNKNOWN')}",
            "differential_psi": pressure,
            "tubing_pressure_psi": pressure,
            "temp_f": _f(r.get("temperature")),
            "axial_lbf": _f(r.get("axial_load")),
            "util_pct": round(pressure / 10_000.0 * 100.0, 1),
            "action": r.get("action", "none"),
            "action_value": _f(r.get("action_value")),
            "reason": r.get("reason", ""),
            "agent": r.get("agent", "SYSTEM"),
            "outcome": r.get("outcome", "PENDING"),
            "score": _f(r.get("score"), 0.5),
            "notes": r.get("notes", ""),
            "duration": _f(r.get("duration")),
            "tags": [x.strip() for x in r.get("tags", "").split(",") if x.strip()],
            "context": {
                "source": "campos_csv",
                "source_id": source_id,
                "depth": _f(r.get("depth")),
                "formation_type": r.get("formation_type", "UNKNOWN"),
            },
        })
        imported += 1
    return {"imported": imported, "before": before, "total": len(memory.all())}


def simulate_future_well(layers: list[dict] | None = None, drilling_rows: list[dict] | None = None) -> dict:
    """Layer-by-layer future well response for the Campos demo."""
    layers = layers or _active_formations()
    if drilling_rows is None:
        drilling_rows = _active_drilling()
    if drilling_rows:
        samples = sorted(drilling_rows, key=lambda x: x["depth"])
        best = max(layers, key=lambda x: x["reservoir_quality"], default=None)
        return {
            "formations": layers,
            "samples": samples,
            "summary": {
                "target_depth": max((x["depth"] for x in samples), default=0),
                "estimated_time_hr": round(sum(100.0 / max(x["rop"], 1.0) for x in samples if x["rop"] > 0), 1),
                "max_risk": round(max((x["risk"] for x in samples), default=0), 2),
                "oil_index": round(sum(x["oil_index"] for x in samples), 1),
                "best_zone": best["formation_name"] if best else "Unknown",
                "best_zone_depth": [best["depth_start"], best["depth_end"]] if best else [0, 0],
                "source": "uploaded_drilling_csv",
            },
        }
    samples: list[dict] = []
    totals = {"time_hr": 0.0, "oil_index": 0.0, "risk": 0.0}
    for layer in layers:
        step = max(25.0, layer["thickness"] / 8.0)
        depth = layer["depth_start"]
        while depth <= layer["depth_end"] + 1e-6:
            k = max(layer["permeability"], 0.01)
            por = layer["porosity"]
            oil = layer["oil_saturation"]
            pressure = depth * layer["pressure_gradient"]
            temp = 68.0 + depth * layer["temperature_gradient"]
            hardness = (
                1.45 if layer["formation_name"].lower() == "salt"
                else 1.25 if layer["formation_name"].lower() == "shale"
                else 0.92 if layer["formation_name"].lower() == "sandstone"
                else 1.05
            )
            rop = max(18.0, 118.0 / hardness * (0.75 + por) * (0.92 + min(k, 180) / 500.0))
            risk = min(1.0, 0.12 + pressure / 12_000.0 + hardness * 0.11 + (1.0 - por) * 0.12)
            samples.append({
                "depth": round(depth, 1),
                "formation": layer["formation_name"],
                "pressure": round(pressure, 1),
                "temperature": round(temp, 1),
                "rop": round(rop, 1),
                "risk": round(risk, 3),
                "oil_index": round(por * oil * math.log10(k + 1.0), 3),
            })
            depth += step
        totals["time_hr"] += layer["thickness"] / max(rop, 1.0)
        totals["oil_index"] += layer["thickness"] * layer["porosity"] * layer["oil_saturation"]
        totals["risk"] = max(totals["risk"], samples[-1]["risk"])

    best = max(layers, key=lambda x: x["reservoir_quality"], default=None)
    return {
        "formations": layers,
        "samples": samples,
        "summary": {
            "target_depth": max((x["depth_end"] for x in layers), default=0),
            "estimated_time_hr": round(totals["time_hr"], 1),
            "max_risk": round(totals["risk"], 2),
            "oil_index": round(totals["oil_index"], 1),
            "best_zone": best["formation_name"] if best else "Unknown",
            "best_zone_depth": [best["depth_start"], best["depth_end"]] if best else [0, 0],
            "source": "formation_model",
        },
    }


def geo_relief(layers: list[dict] | None = None) -> dict:
    """Structural relief DERIVED from the loaded formation table: a structural
    high (dome) sits over each reservoir zone, taller where reservoir quality is
    better. The target sealing point is the crest of the BEST zone — where the
    simulation lands the well and sets the packer. Same CSV → same surface & target;
    a different CSV → different domes & target. (The areal shape is modelled — a
    formation table is 1-D — but it is fully determined by the CSV, not random.)"""
    layers = layers or _active_formations()
    xs = [round(i * 0.5, 2) for i in range(33)]   # 0..16 km
    ys = [round(i * 0.5, 2) for i in range(25)]   # 0..12 km
    XR, YR = (0.0, 16.0), (0.0, 12.0)

    # one deterministic dome per layer, positioned + sized from the layer's data
    domes = []
    for i, l in enumerate(layers):
        s = int(l.get("depth_start", 0)) * 2654435761 + (i + 1) * 40503
        cx = XR[0] + ((s % 997) / 997.0) * (XR[1] - XR[0])
        cy = YR[0] + (((s // 997) % 991) / 991.0) * (YR[1] - YR[0])
        q = float(l.get("reservoir_quality", 0.0))
        amp = 28.0 + q * 1.15                       # taller over better rock
        sig = 1.6 + float(l.get("thickness", 300.0)) / 1400.0
        domes.append({"cx": cx, "cy": cy, "amp": amp, "sig": sig, "q": q, "layer": l})

    def field(x: float, y: float) -> float:
        v = 8.0 * math.sin(x * 0.28) + 6.0 * math.cos(y * 0.30)   # gentle regional trend
        for d in domes:
            v += d["amp"] * math.exp(-(((x - d["cx"]) ** 2 + (y - d["cy"]) ** 2) / (2 * d["sig"] ** 2)))
        return v

    raw = [[field(x, y) for x in xs] for y in ys]
    mean = sum(v for row in raw for v in row) / (len(xs) * len(ys))
    z = [[round(v - mean, 1) for v in row] for row in raw]

    # target sealing point = crest of the best reservoir zone
    best = max(domes, key=lambda d: d["q"], default=None)
    target = None
    if best:
        bl = best["layer"]
        target = {
            "x": round(best["cx"], 2), "y": round(best["cy"], 2),
            "relief_m": round(field(best["cx"], best["cy"]) - mean, 1),
            "zone": bl.get("formation_name", "Unknown"),
            "depth_ft": [bl.get("depth_start", 0), bl.get("depth_end", 0)],
            "reservoir_quality": round(best["q"], 1),
        }

    horizons = [{
        "name": l["formation_name"],
        "top": l["depth_start"],
        "base": l["depth_end"],
        "quality": l["reservoir_quality"],
        "oil_saturation": l["oil_saturation"],
    } for l in layers]

    if target:
        rec = (f"Target seal point at the {target['zone']} crest "
               f"({target['depth_ft'][0]:.0f}–{target['depth_ft'][1]:.0f} ft, "
               f"reservoir quality {target['reservoir_quality']:.0f}/100). Land the "
               f"future well on this structural high and set the packer here; avoid "
               f"the low-quality intervals. This target is tied to the loaded dataset.")
    else:
        rec = "Load a formation dataset to compute the structural relief and seal target."

    return {
        "surface": {"x": xs, "y": ys, "z": z},
        "horizons": horizons,
        "target": target,
        "structural_high": target or {"x": 8.0, "y": 6.0, "relief_m": max(max(r) for r in z)},
        "recommendation": rec,
    }


def snapshot() -> dict:
    """The active dataset — the last uploaded one if present, else the bundled
    Campos pack. Reflects across refreshes and backend restarts."""
    layers = _active_formations()
    drilling_rows = _active_drilling()
    if has_uploaded():
        dataset = (_UPLOADED or {}).get("dataset", "Uploaded future-well pack")
        episode_rows = (_UPLOADED or {}).get("episode_rows", 0)
    else:
        dataset = "Campos synthetic future-well pack"
        episode_rows = len(_episode_records())
    return {
        "dataset": dataset,
        "formations": layers,
        "episode_rows": episode_rows,
        "drilling_rows": len(drilling_rows),
        "simulation": simulate_future_well(layers, drilling_rows),
    }


def uploaded_snapshot(formation_csv: str, episodes_csv: str | None = None,
                      drilling_csv: str | None = None) -> dict:
    """Persist the uploaded CSVs as the active dataset, then return its snapshot."""
    set_uploaded(formation_csv, episodes_csv, drilling_csv)
    return snapshot()


# Restore the last-loaded dataset (if any) at import time.
_load_uploaded()
