import json
from pathlib import Path
from fastapi import APIRouter

router = APIRouter(prefix="/api/force2020", tags=["force-2020"])
DATA = Path(__file__).resolve().parents[1] / "data" / "force2020_summary.json"

@router.get("/summary")
def force_summary():
    if not DATA.exists(): return {"available": False, "message": "FORCE dataset has not been imported"}
    return {"available": True, **json.loads(DATA.read_text())}

@router.get("/visualization")
def force_visualization():
    if not DATA.exists(): return {"available": False, "message": "FORCE dataset has not been imported"}
    data = json.loads(DATA.read_text())
    keys = {"well_id","x_loc","y_loc","z_loc","NPHI","GR","RDEP","RHOB",
            "FORCE_2020_LITHOFACIES_LITHOLOGY","FORCE_2020_LITHOFACIES_CONFIDENCE","hci_score"}
    points = [{k: v for k, v in row.items() if k in keys} for row in data["intervals"]
              if row.get("x_loc") is not None and row.get("y_loc") is not None
              and row.get("z_loc") is not None and row.get("hci_score") is not None]
    return {"available": True, "dataset": data["dataset"], "mode": data["mode"],
            "well_count": data["well_count"], "interval_count": data["interval_count"],
            "visualized_count": len(points), "intervals": points, "disclaimer": data["disclaimer"]}
