from fastapi import APIRouter, Query

from .ml.oil_prospectivity import build_volume

router = APIRouter(prefix="/api/prospectivity", tags=["prospectivity"])


@router.get("/volume")
def prospectivity_volume(nx: int = Query(34, ge=12, le=60),
                         ny: int = Query(26, ge=10, le=50),
                         seed: int = Query(73, ge=0, le=1_000_000)):
    return build_volume(nx=nx, ny=ny, seed=seed)
