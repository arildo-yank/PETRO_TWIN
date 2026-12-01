from fastapi import APIRouter
from pydantic import BaseModel
from .ml.scientific_study import active, validate_and_activate

router = APIRouter(prefix="/api/studies", tags=["scientific-studies"])

class StudyUpload(BaseModel):
    name: str
    csv_text: str
    crs: str
    xy_unit: str
    depth_unit: str
    depth_reference: str

@router.post("/validate-and-activate")
def upload_study(req: StudyUpload):
    return validate_and_activate(req.csv_text, req.model_dump(exclude={"csv_text"}))

@router.get("/active")
def active_study():
    study = active()
    if not study: return {"active": False}
    return {"active": True, "study_id": study["study_id"], "created_at": study["created_at"], "sha256": study["sha256"], "metadata": study["metadata"], "qc": study["qc"]}
