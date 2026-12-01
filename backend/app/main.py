"""
FastAPI application — REST control surface + WebSocket telemetry stream for the
YANKCO packer digital twin.

A single background task integrates the physics engine at a fixed rate and
broadcasts each snapshot to all connected control-room clients.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import re

from dotenv import load_dotenv

load_dotenv()  # Optional infrastructure settings; Copilot credentials are per request.

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .agent.council import AdvisoryCouncil
from .agent.graph import CopilotGraph
from .agent.llm import Copilot, OPENAI_ENDPOINTS
from .phoenix_api import router as phoenix_router
from .prospectivity_api import router as prospectivity_router
from .study_api import router as study_router
from .force_api import router as force_router
from .physics.datasheet import catalog
from .physics.engine import SimulationEngine

engine = SimulationEngine()
copilot = CopilotGraph(engine)

app = FastAPI(title="YANKCO Packer Digital Twin", version="1.0.0")
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)
app.include_router(phoenix_router)
app.include_router(prospectivity_router)
app.include_router(study_router)
app.include_router(force_router)


class ConnectionManager:
    def __init__(self):
        self.active: set[WebSocket] = set()

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active.add(ws)

    def disconnect(self, ws: WebSocket):
        self.active.discard(ws)

    async def broadcast(self, payload: dict):
        dead = []
        for ws in self.active:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


manager = ConnectionManager()


async def _sim_loop():
    while True:
        try:
            snap = engine.step()
            await manager.broadcast(snap)
        except asyncio.CancelledError:
            raise
        except Exception:
            logging.exception("sim loop tick failed; continuing")
        await asyncio.sleep(engine.dt)


@app.on_event("startup")
async def _startup():
    app.state.sim_task = asyncio.create_task(_sim_loop())
    # train the episode success-model from the bundled seed + any live memory so
    # the learned P(success) is available immediately (best-effort, non-fatal).
    try:
        from .agent.memory_integration import get_memory
        from .ml.episode_trainer import train_from_memory
        m = train_from_memory(get_memory().memory)
        logging.info("episode model trained at startup: %s", m.get("backend"))
    except Exception:
        logging.exception("episode model startup training skipped")


@app.on_event("shutdown")
async def _shutdown():
    app.state.sim_task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await app.state.sim_task


# ---- request models -----------------------------------------------------
class CommandReq(BaseModel):
    command: str


class SetpointReq(BaseModel):
    target_depth_ft: float | None = None
    rotation_rpm: float | None = None
    set_down_weight_klbf: float | None = None
    tubing_surface_psi: float | None = None
    annulus_surface_psi: float | None = None
    tubing_fluid_ppg: float | None = None
    annulus_fluid_ppg: float | None = None
    injecting: bool | None = None
    injection_temp_f: float | None = None


class SpecReq(BaseModel):
    id_key: str


class CopilotReq(BaseModel):
    question: str


class CouncilReq(BaseModel):
    question: str | None = None


class DrillRiskReq(BaseModel):
    scenario: str = "normal"
    intensity: float = 1.0
    window: list | None = None


class WhatIfReq(BaseModel):
    inc: float = 68.0
    azi: float = 85.0
    target_inc: float = 88.0
    target_azi: float = 85.0
    offset_azi: float = 74.0
    n: int = 10000


class SurveySample(BaseModel):
    md: float
    actual: float
    plan: float | None = None


class TrajectoryReq(BaseModel):
    inc: list[SurveySample] | None = None
    azi: list[SurveySample] | None = None
    horizon_m: float = 150.0


class PressureTestMemoryReq(BaseModel):
    passed: bool | None = None
    target: float | None = None
    decay: float | None = None
    seal_margin: float | None = None
    peak: float | None = None
    duration: float | None = None
    notes: str | None = None


class InterventionMemoryReq(BaseModel):
    action: str
    value: float = 0.0
    agent: str = "HUMAN"
    notes: str | None = None


class CamposCsvReq(BaseModel):
    formation_csv: str
    episodes_csv: str | None = None
    drilling_csv: str | None = None


# ---- REST ----------------------------------------------------------------
@app.get("/api/health")
def health():
    return {"status": "ok", "copilot_mode": copilot.mode, "rag_backend": copilot.rag_backend}


@app.get("/api/catalog")
def get_catalog():
    return {"catalog": catalog()}


@app.get("/api/state")
def get_state():
    return engine.latest()


@app.post("/api/command")
def post_command(req: CommandReq):
    return engine.set_command(req.command)


@app.post("/api/setpoints")
def post_setpoints(req: SetpointReq):
    return engine.update_setpoints(**req.model_dump(exclude_none=True))


@app.post("/api/spec")
def post_spec(req: SpecReq):
    return engine.load_spec(req.id_key)


@app.post("/api/ai/release")
def post_ai_release():
    return engine.release_ai()


@app.post("/api/ai/drill_risk")
def post_drill_risk(req: DrillRiskReq):
    from .ml import drill_ai
    return drill_ai.risk_forecast(req.scenario, req.intensity, req.window)


@app.post("/api/ai/whatif")
def post_whatif(req: WhatIfReq):
    from .ml import drill_ai
    return drill_ai.whatif_optimize(req.inc, req.azi, req.target_inc,
                                    req.target_azi, req.offset_azi, min(req.n, 50000))


@app.post("/api/ai/trajectory")
def post_trajectory(req: TrajectoryReq):
    from .ml import trajectory_time_machine as tm
    inc = [s.model_dump() for s in req.inc] if req.inc else None
    azi = [s.model_dump() for s in req.azi] if req.azi else None
    return tm.project_trajectory(inc, azi, req.horizon_m)


@contextlib.contextmanager
def request_copilot(request: Request):
    provider = request.headers.get("x-llm-provider", "offline")
    model = request.headers.get("x-llm-model", "").strip()
    key = request.headers.get("x-llm-key", "").strip()
    if provider == "offline":
        yield copilot.copilot
        return
    if provider not in {*OPENAI_ENDPOINTS, "claude", "ollama", "compatible"}:
        raise HTTPException(400, "Unsupported LLM provider.")
    if not re.fullmatch(r"[A-Za-z0-9_.:/@+\-]{1,160}", model):
        raise HTTPException(400, "Enter a valid model identifier.")
    if len(key) > 4096 or (not key and provider != "ollama"):
        raise HTTPException(400, "Enter a valid API key for this provider.")
    try:
        client = Copilot(engine, provider, model, key)
    except Exception:
        raise HTTPException(400, "The selected provider could not be configured.") from None
    try:
        yield client
    finally:
        client.close()


@app.post("/api/copilot")
def post_copilot(req: CopilotReq, request: Request):
    with request_copilot(request) as client:
        return copilot.ask(req.question, client)


@app.post("/api/council")
def post_council(req: CouncilReq, request: Request):
    q = (req.question or "").strip() or None
    with request_copilot(request) as client:
        return AdvisoryCouncil(engine, client).deliberate(q)


@app.get("/api/memory/episodes")
def get_memory_episodes(limit: int = 20):
    from dataclasses import asdict
    from .agent.memory_integration import get_memory
    mem = get_memory().memory
    return {"episodes": [asdict(e) for e in mem.recent(limit)], "stats": mem.statistics()}


@app.get("/api/memory/stats")
def get_memory_stats():
    from .agent.memory_integration import get_memory
    m = get_memory().memory
    return {"stats": m.statistics(), "patterns": m.success_patterns()}


@app.get("/api/memory/relevant")
def get_memory_relevant(n: int = 5):
    from .agent.memory_integration import get_memory
    return get_memory().relevant(engine.latest(), n=n)


@app.post("/api/memory/train")
def post_memory_train():
    from .agent.memory_integration import get_memory
    from .ml.episode_trainer import train_from_memory
    return train_from_memory(get_memory().memory)


@app.post("/api/memory/train_torch")
def post_memory_train_torch():
    """Train the success model with PyTorch (autograd + Adam) and return the rich
    exploration diagnostics (training curve, feature importance, ROC, confusion,
    distributions, cross-plot points). Falls back to a NumPy fit if torch is
    absent — the payload's `backend` field reports which actually ran."""
    from .agent.memory_integration import get_memory
    from .ml.torch_trainer import train_with_diagnostics
    return train_with_diagnostics(get_memory().memory)


@app.post("/api/memory/pressure_test")
def post_memory_pressure_test(req: PressureTestMemoryReq):
    from dataclasses import asdict
    from .agent.memory_integration import get_memory
    result = {
        "pass": req.passed,
        "target": req.target,
        "decay": req.decay,
        "seal_margin": req.seal_margin,
        "peak": req.peak,
        "duration": req.duration or 0.0,
        "notes": req.notes or (
            "Pressure test passed." if req.passed is True else
            "Pressure test failed." if req.passed is False else
            "Pressure test recorded."
        ),
    }
    ep = get_memory().record_pressure_test(engine.latest(), result)
    return {"ok": True, "episode": asdict(ep)}


@app.post("/api/memory/intervention")
def post_memory_intervention(req: InterventionMemoryReq):
    from dataclasses import asdict
    from .agent.memory_integration import get_memory
    ep = get_memory().record_intervention(
        engine.latest(),
        req.action,
        req.value,
        req.agent or "HUMAN",
        req.notes or "",
    )
    return {"ok": True, "episode": asdict(ep)}


@app.get("/api/campos/data")
def get_campos_data():
    from .ml import campos_geo
    return campos_geo.snapshot()


@app.post("/api/campos/load")
def post_campos_load():
    from .agent.memory_integration import get_memory
    from .ml import campos_geo
    from .ml.episode_trainer import train_from_memory
    imported = campos_geo.import_campos_episodes(get_memory().memory)
    model = train_from_memory(get_memory().memory)
    return {"ok": True, "import": imported, "model": model, "data": campos_geo.snapshot()}


@app.post("/api/campos/load_csv")
def post_campos_load_csv(req: CamposCsvReq):
    from .agent.memory_integration import get_memory
    from .ml import campos_geo
    from .ml.episode_trainer import train_from_memory
    rows = campos_geo.parse_episode_records(req.episodes_csv or "") if req.episodes_csv else []
    imported = campos_geo.import_campos_episode_rows(rows, get_memory().memory) if rows else {
        "imported": 0, "before": len(get_memory().memory.all()), "total": len(get_memory().memory.all())
    }
    model = train_from_memory(get_memory().memory)
    return {"ok": True, "import": imported, "model": model,
            "data": campos_geo.uploaded_snapshot(req.formation_csv, req.episodes_csv, req.drilling_csv)}


@app.post("/api/campos/simulate")
def post_campos_simulate():
    from .ml import campos_geo
    return campos_geo.simulate_future_well()


@app.post("/api/campos/geo")
def post_campos_geo():
    from .ml import campos_geo
    return campos_geo.geo_relief()


@app.post("/api/campos/geo_csv")
def post_campos_geo_csv(req: CamposCsvReq):
    from .ml import campos_geo
    return campos_geo.geo_relief(campos_geo.parse_formations(req.formation_csv))


# ---- WebSocket -----------------------------------------------------------
@app.websocket("/ws/telemetry")
async def ws_telemetry(ws: WebSocket):
    await manager.connect(ws)
    try:
        await ws.send_json(engine.latest())
        while True:
            await ws.receive_text()  # keepalive; ignore client messages
    except WebSocketDisconnect:
        manager.disconnect(ws)
    except Exception:
        manager.disconnect(ws)
