# DAIKN — Distributed AI Knowledge Network

A role-gated enterprise RAG application built with FastAPI, LangGraph, ChromaDB, SQLite, React and Vite.

## Structure

- `backend/` — FastAPI server, five-agent LangGraph pipeline, departmental node registry, RBAC/audit storage, privacy guard, ingestion, evaluation harness and tests
- `frontend/` — React/Vite web cockpit (query, reasoning graph, conflicts, document studio, audit and evaluation views)

## Quick start

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install --no-cache-dir -r requirements.txt
cp .env.example .env   # add GEMINI_API_KEY for model-backed mode
python web_server.py   # http://localhost:8000
```

Set `DAIKN_OFFLINE=1` to run without Gemini calls. Seeded demo accounts are defined in `backend/storage.py`; replace the demo credentials before deploying.

### Frontend

```bash
cd frontend
npm install
npm run dev            # http://localhost:5173
```

For local development the Vite server proxies API requests to the backend. `npm run build` outputs static assets for deployment.

## Tests and evaluation

```bash
cd backend
python -m unittest discover -s tests
DAIKN_OFFLINE=1 python -m eval.runner
```

The frontend end-to-end suite is available with `npm run test:e2e` after installing Playwright browsers.
