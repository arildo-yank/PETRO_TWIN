# PETRO TWIN — FastAPI backend (RTTS twin + Phoenix inversion engine)
# Build context is the REPO ROOT so both `backend/` and `phoenix_inversion/`
# are available (backend imports phoenix_inversion via a repo-root sys.path).
FROM python:3.11-slim

# libgomp1 is needed by the OpenBLAS-backed numpy/scipy wheels at runtime.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

# Optional: PyTorch (CPU-only) powers the trained 1D-CNN drilling-risk model.
# Non-fatal — if it can't install, the app serves the NumPy matched-filter CNN.
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
    || echo "torch not installed — using NumPy CNN fallback"

COPY backend/ backend/
COPY phoenix_inversion/ phoenix_inversion/

WORKDIR /app/backend
EXPOSE 8000

# Healthcheck hits the FastAPI health route.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://localhost:8000/api/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
