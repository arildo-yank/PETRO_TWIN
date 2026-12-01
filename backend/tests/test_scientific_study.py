import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ml.scientific_study import validate_and_activate  # noqa: E402

META = {"name":"QC test","crs":"EPSG:32755","xy_unit":"m","depth_unit":"m","depth_reference":"TVDSS"}

def test_rejects_non_spatial_legacy_csv():
    result = validate_and_activate("formation_name,porosity\nSand,0.2", META)
    assert not result["valid"] and result["errors"]

def test_accepts_auditable_multiwell_study(tmp_path, monkeypatch):
    import app.ml.scientific_study as study
    monkeypatch.setattr(study, "STORE", tmp_path)
    monkeypatch.setattr(study, "ACTIVE", tmp_path / "active.json")
    head = "well_id,x,y,top_depth,base_depth,formation,porosity,permeability,water_saturation,oil_saturation"
    rows = [f"W{i},{i*100},{i*80},2000,2100,Sand,{.20+i*.01},{100+i*10},.3,.65" for i in range(1,4)]
    result = validate_and_activate(head + "\n" + "\n".join(rows), META)
    assert result["valid"] and result["wells"] == 3 and result["study_id"].startswith("ST-")
