"""Strict ingestion, QC, provenance and persistence for scientific studies."""
from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path

REQUIRED = {"well_id", "x", "y", "top_depth", "base_depth", "formation",
            "porosity", "permeability", "water_saturation", "oil_saturation"}
STORE = Path(__file__).resolve().parents[2] / "data" / "studies"
ACTIVE = STORE / "active.json"


def validate_and_activate(csv_text: str, metadata: dict) -> dict:
    errors, warnings = [], []
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    headers = {str(h).strip().lower() for h in (reader.fieldnames or [])}
    missing = sorted(REQUIRED - headers)
    if missing:
        return {"valid": False, "errors": [f"Missing required column: {x}" for x in missing], "warnings": [], "rows": 0}
    crs = str(metadata.get("crs", "")).strip().upper()
    if not crs.startswith("EPSG:") or not crs[5:].isdigit(): errors.append("CRS must use EPSG:#### format")
    if metadata.get("xy_unit") not in {"m", "ft"}: errors.append("XY unit must be m or ft")
    if metadata.get("depth_unit") not in {"m", "ft"}: errors.append("Depth unit must be m or ft")
    if metadata.get("depth_reference") not in {"TVDSS", "TVD", "MD"}: errors.append("Depth reference must be TVDSS, TVD or MD")
    records = []
    for line, raw in enumerate(reader, 2):
        try:
            r = {k.strip().lower(): v for k, v in raw.items()}
            item = {"well_id": r["well_id"].strip(), "formation": r["formation"].strip(),
                    **{k: float(r[k]) for k in ("x","y","top_depth","base_depth","porosity","permeability","water_saturation","oil_saturation")}}
            if not item["well_id"] or not item["formation"]: raise ValueError("empty well_id or formation")
            if item["base_depth"] <= item["top_depth"]: raise ValueError("base_depth must exceed top_depth")
            if not 0 <= item["porosity"] <= .6: raise ValueError("porosity must be a fraction between 0 and 0.6")
            if item["permeability"] < 0: raise ValueError("permeability cannot be negative")
            if not 0 <= item["water_saturation"] <= 1 or not 0 <= item["oil_saturation"] <= 1: raise ValueError("saturations must be fractions between 0 and 1")
            if item["water_saturation"] + item["oil_saturation"] > 1.05: raise ValueError("oil + water saturation exceeds 1.05")
            records.append(item)
        except (ValueError, TypeError, KeyError) as exc: errors.append(f"Line {line}: {exc}")
    wells = sorted({r["well_id"] for r in records})
    if len(wells) < 3: errors.append("At least 3 spatially distinct wells are required")
    coords = {(r["x"], r["y"]) for r in records}
    if len(coords) < 3: errors.append("At least 3 distinct XY control locations are required")
    formations = sorted({r["formation"] for r in records})
    for formation in formations:
        n = len({(r["x"], r["y"]) for r in records if r["formation"] == formation})
        if n < 3: errors.append(f"Formation {formation}: needs controls from at least 3 locations")
    if len(records) < 10: warnings.append("Fewer than 10 intervals: uncertainty will be high")
    if errors: return {"valid": False, "errors": errors, "warnings": warnings, "rows": len(records), "wells": len(wells)}
    digest = hashlib.sha256((csv_text + json.dumps(metadata, sort_keys=True)).encode()).hexdigest()
    payload = {"study_id": f"ST-{digest[:12].upper()}", "version": 1, "created_at": datetime.now(timezone.utc).isoformat(),
               "sha256": digest, "metadata": metadata, "records": records,
               "qc": {"valid": True, "errors": [], "warnings": warnings, "rows": len(records), "wells": len(wells), "formations": len(formations)}}
    STORE.mkdir(parents=True, exist_ok=True)
    (STORE / f"{payload['study_id']}.json").write_text(json.dumps(payload, indent=2))
    ACTIVE.write_text(json.dumps(payload, indent=2))
    return {**payload["qc"], "study_id": payload["study_id"], "sha256": digest, "metadata": metadata}


def active() -> dict | None:
    try: return json.loads(ACTIVE.read_text()) if ACTIVE.exists() else None
    except Exception: return None
