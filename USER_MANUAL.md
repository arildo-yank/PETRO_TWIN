# PETRO TWIN — User Manual (Guided Tour of the Live App)

A hands-on walkthrough of the **running** application. For every Halliburton
*"Good to Have"* capability, it tells you **where** it is on screen, **what to
click / type**, and **what you should see**.

> **Open it:** <http://localhost:5173>
> Start the backend and frontend using the [README](README.md). The Copilot defaults to offline until you configure a provider.

---

## The screen at a glance

Top bar: title + three **tabs** and a **Copilot: \<provider\>** status pill.

| Tab | What it is |
|---|---|
| **Control Room** | The live RTTS® packer digital twin — streaming, controls, alarms, Copilot |
| **Phoenix Inversion** | Bayesian seismic inversion (geophysics / ML depth) |
| **LOGIX Case Study** | Autonomous drilling / O&G domain case study |

**Control Room layout** (three columns):
- **Left:** `Tool Operation` (commands + setpoint sliders) · `Packer Integrity`
- **Center:** `KPI strip` · `Real-time Trends (4 Hz)` · `Wellbore Section` (double-click → 3D)
- **Right:** `Alarms` · `AI Copilot`

---

## Guided tour by capability

### 1. Streaming / real-time telemetry
**Where:** Control Room → center → **Real-time Trends** panel (header says `4 Hz stream`).
**Do:** just watch — the curves advance continuously; the KPI strip updates live.
**Proves:** a genuine producer→stream→consumer pipeline (backend emits a typed
snapshot at 4 Hz over WebSocket; the chart is a rolling time-series buffer).
**Also try:** double-click the **Wellbore Section** panel → live **3D** fluid view.
**See it raw:** `curl -s http://localhost:5173/api/state`

### 2. Digital Twin / IoT / Industrial data  ✅ core
**Where:** Control Room → left → **Tool Operation**.
**Do (run the real RTTS setting sequence):**
1. **Run In** →
2. raise **Rotation** slider and let **accumulated turns ≥ 3**, then **Release J-slot** →
3. **Set Packer** →
4. **Pressure Test** →
5. **Equalize & Unset** to retrieve.
**Proves:** physics-grounded twin bounded by the published **H08344** ratings.
Watch **Packer Integrity** energize and the **Trends** show the four Lubinski
tubing effects respond. It is not a scripted animation — the state machine and
mechanics react to your setpoints.

### 3. GenAI — Agentic LLM Copilot (LangGraph-style) + tool-use
**Where:** Control Room → right → **AI Copilot**.
**Do:** click a suggestion chip (e.g. **"Are we within the pressure envelope?"**)
or type your own question.
**Proves:** under each answer a **meta line** shows `deepseek · tools: get_telemetry,
check_envelope` — the agent grounded its answer by **calling tools** on the live
twin, not by guessing. The numbers in the answer match the KPI strip.

### 4. RAG (Retrieval-Augmented Generation)  ✅ live
**Where:** same **AI Copilot** box (RAG runs inside every answer).
**Do:** ask a knowledge question, e.g. **"Why is the tubing buckling?"** or
**"Can I unset the packer under pressure?"**
**Proves:** the agent retrieves RTTS domain chunks before answering. The UI meta
line shows the tools; to **see the retrieved sources**, hit the API:
```bash
curl -s -X POST http://localhost:5173/api/copilot \
  -H 'Content-Type: application/json' \
  -d '{"question":"What is the current tubing pressure and are we within the operating envelope?"}' | python3 -m json.tool
```
Look for **`rag_sources`** (e.g. `proc.alarms`, `proc.lubinski`, `proc.set_sequence`)
and **`rag_backend`** in the JSON — retrieval and tool-use in the same call.

### 5. Safety architecture (defense-in-depth)
**Where:** Control Room → right → **Alarms**, and the red banner above a Copilot answer.
**Do:** push a setpoint past a rating (e.g. crank **Tubing surface P** high after
setting) until an alarm fires (`OVERPRESSURE`, `SEAL_LOSS`, …), then ask the Copilot
about status.
**Proves:** a **deterministic safety gate runs *before* the LLM** — a critical alarm
banner is shown regardless of what the model says, so a hallucination can never
suppress a real breach warning.

### 6. Heavy Industry / O&G domain depth
**Where:** the **LOGIX Case Study** and **Phoenix Inversion** tabs.
**Do:** open **LOGIX Case Study** (autonomous drilling / steering, Petronas Dulang);
open **Phoenix Inversion**, set **Ruído / Wavelet / Seed**, click **▶ Inversão
Acústica** and **▶ Inversão Elástica (AVO) + Fácies**.
**Proves:** breadth across three subsurface disciplines — completions (the packer
twin), drilling (LOGIX), and geophysics (Phoenix Bayesian inversion).

### 7. Local / private LLM (Ollama)  🟡 privacy path
**Where:** the **Copilot provider pill** (top-right / Copilot header).
**Today:** it reads **DeepSeek** (best tool-calling). The same Copilot has an
**Ollama** provider branch and the RAG embeddings can use Ollama `nomic-embed-text`,
so the whole thing can run **on-prem with no data leaving the network** by setting
`OLLAMA_BASE_URL` — the deploy host already has an Ollama runtime installed.

### 8. Data lineage / metadata (provenance)
**Where:** **Alarms** panel + Copilot answers that cite ratings.
**Proves:** every alarm bound traces to a **named source document** (Halliburton RTTS
data sheet **H08344**) — each threshold has a citable origin, and one typed snapshot
schema flows backend → WebSocket → frontend (schema governance in miniature).

---

## 60-second demo script (for a reviewer)

1. Open <http://localhost:5173> — confirm the Copilot indicator shows **offline**, or select your own model.
2. **Control Room** → **Run In**, raise **Rotation**, **Release J-slot**, **Set Packer**.
3. Watch **Trends (4 Hz)** and **Packer Integrity** react.
4. Ask the Copilot **"Are we within the pressure envelope?"** → see the `tools:` trace.
5. Run the `curl` in §4 → see `rag_sources` (RAG proof).
6. **Phoenix Inversion** → run **Inversão Acústica** for the geophysics/ML depth.

> Prefer the API? The backend exposes interactive documentation at `http://localhost:8000/docs`.
