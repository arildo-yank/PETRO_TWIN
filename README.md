# PETRO_TWIN · Reservoir-to-Well Digital Twin

PETRO_TWIN is a local engineering simulator for downhole packer operations. The Control Room displays simulated pressure, axial load, temperature, alarms and tubing effects. You can run the demo with sample data and ask the offline Copilot about the current state. A cloud model is optional.

[Início rápido em português](README.pt-BR.md) · [User manual](USER_MANUAL.md) · [Deployment](deploy/README.md)

## Run locally

Install **Python 3.11** and **Node.js 22 with npm**. Download or clone this repository, then open a terminal at the project root. Keep both terminals below running.

### 1. Start the backend

**macOS or Linux**

```bash
cd backend
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --port 8000
```

**Windows PowerShell**

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
```

Open [API health](http://127.0.0.1:8000/api/health) to check for `"status":"ok"` and `"copilot_mode":"offline"`. The [API reference](http://127.0.0.1:8000/docs) lists the available routes.

### 2. Start the frontend

In a **second terminal**, start from the project root:

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5174 --strictPort
```

Open the [Control Room](http://127.0.0.1:5174/operations). Port **5174** is the frontend. It forwards API and WebSocket traffic to the backend on **8000**.

### 3. Run your first simulation

1. Wait for **Live telemetry** in the header.
2. Click **Demo** in **Control Room**. Watch the simulated operating phase, pressure trends and alarms. Click it again to stop the scripted sequence.
3. With **Copilot: Offline**, ask **“Are we within the pressure envelope?”**. The built-in reasoner can answer from the simulated state without an API key.
4. Use **AI Council** to run a separate advisory assessment, or open **User Manual** for a guided tour.

This project is an engineering demonstration. Its simulated outputs and Copilot responses are for evaluation and training, and must not be used to operate a real well.

## Use your own model

In the Control Room header, click **Copilot ⚙**. Select a provider, enter the exact **Model ID** supplied by that provider, enter your own **API key**, and click **Use model**. Ask a test question to confirm the connection.

| Provider | Configuration |
| --- | --- |
| OpenAI, Anthropic Claude, DeepSeek, Google Gemini, OpenRouter | Use the model ID and API key from your provider. |
| Ollama | Run Ollama on the backend host, install the model you want to use, and enter its model ID. The key can be blank. The default endpoint is `http://127.0.0.1:11434/v1`. |
| OpenAI-compatible | Set `COPILOT_COMPATIBLE_BASE_URL` on the backend and restart it. Select **OpenAI-compatible** and enter the model ID and key in the app. |

Use a model that supports tool calling for the live Copilot. The **AI Council** can also use compatible text-only models. The key stays in the current browser tab's memory and is relayed by the backend to the selected provider when you use these features. Reload the page or choose **Offline** to clear it. Cloud providers receive relevant simulation context. Use HTTPS for any deployment reached over a network.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Port 5174 already in use | Pick a free frontend port, such as 5175, in the npm command and open that port. |
| API health fails or telemetry keeps reconnecting | Check the backend terminal. Vite expects the API on port 8000. |
| Copilot falls back to offline after a cloud request | Check the model ID, key, provider access and tool-calling support. For a compatible endpoint, check the server setting. |
| Installing dependencies fails | Check the Python and Node versions, then run the install command again from the correct directory. |

## Project layout

- `frontend/` — React, TypeScript, Vite, and the Control Room interface.
- `backend/` — FastAPI, simulated physics, telemetry and Copilot adapters.
- `phoenix_inversion/` — seismic inversion examples and tests.
- `deploy/` — templates for running the app on your own server.

GitHub stores the source. A running FastAPI backend is required to use the simulator and Copilot. See [Deployment](deploy/README.md) for self-hosting.
