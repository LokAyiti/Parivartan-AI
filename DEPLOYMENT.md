# Parivartan AI — Deployment Guide

Architecture: **Next.js frontend on Vercel** ↔ **FastAPI backend as a
long-running Docker container** (Railway / Render / Fly.io). The backend is
deliberately *not* serverless: `/scrape-jds` drives headless browsers
(Scrapling) and can run for minutes — over Vercel's function timeouts.

```
┌──────────────┐   HTTPS (NEXT_PUBLIC_API_URL)   ┌───────────────────────┐
│ Vercel       │ ───────────────────────────────▶│ Railway/Render/Fly.io │
│ /frontend    │   X-LLM-* headers per request   │ /backend Docker       │
│ (browser)    │◀─────────────────────────────── │ uvicorn app.main:app  │
└──────────────┘                                  └───────────────────────┘
```

## 1. Deploy the backend (Railway)

1. Push the repo to GitHub.
2. Railway → **New Project → Deploy from GitHub repo**.
3. In service settings set:
   - **Builder**: Dockerfile
   - **Dockerfile path**: `backend/Dockerfile`
   - **Build context / root directory**: repository root (the Dockerfile
     copies `parivartan/`, `examples/`, and `backend/app/`).
4. Set environment variables:
   - `FRONTEND_ORIGINS` = `https://<your-app>.vercel.app` (comma-separated
     list allowed; **no trailing slash**)
   - `PORT` is provided by Railway automatically.
5. (Optional, for live scraping) add build arg `INSTALL_SCRAPLING=true`.
   This downloads headless browsers (~1 GB image). Without it,
   `/scrape-jds` degrades to aggregating the seed JD only.
6. Deploy, then copy the public URL, e.g.
   `https://parivartan-api.up.railway.app`.

**Render**: New → Web Service → Docker → Dockerfile path `backend/Dockerfile`,
root directory = repo root, same env vars.

**Fly.io**: `fly launch --dockerfile backend/Dockerfile` from the repo root,
then `fly secrets set FRONTEND_ORIGINS=https://<your-app>.vercel.app`.

## 2. Deploy the frontend (Vercel)

1. Vercel → **Add New → Project** → import the repo.
2. Set **Root Directory** to `frontend`.
3. Environment variable:
   - `NEXT_PUBLIC_API_URL` = the backend URL from step 1
     (e.g. `https://parivartan-api.up.railway.app`, no trailing slash).
4. Deploy. Next.js detects the app automatically (`npm run build`).

## 3. Wire-up checklist

| Piece | Where | Value |
|---|---|---|
| `NEXT_PUBLIC_API_URL` | Vercel env | public backend URL |
| `FRONTEND_ORIGINS` | Railway/Render env | public Vercel URL |
| LLM API key | **browser only** | entered in the app's ⚙ LLM Settings; held in React state + sessionStorage, sent only as `X-LLM-API-Key` header, cleared on tab close |

## Local development

```bash
# backend (repo root)
pip install -r backend/requirements.txt
uvicorn backend.app.main:app --reload --port 8000
# (or: cd backend && uvicorn app.main:app --reload)

# frontend
cd frontend
cp .env.example .env.local   # NEXT_PUBLIC_API_URL=http://localhost:8000
npm install
npm run dev                  # http://localhost:3000
```

## Notes

- **No secrets server-side**: the backend never stores or logs LLM keys;
  they exist only for the lifetime of one request (`backend/app/llm_factory.py`).
- **Scrape jobs are in-memory** (`_JOBS` dict) — fine for a single container;
  use Redis if you ever scale to multiple replicas.
- **Intake interview** is not yet exposed as an endpoint; `/score` returns
  `keywords_missing` which drives the gap view in the UI.
- The `anthropic` provider requires the `anthropic` package (already in
  `backend/requirements.txt`); all other providers use the OpenAI-compatible
  Chat Completions API.
