# Job Agents — CV → Agentic Job Search → Semantic Ranking → Resume Tailoring

An end-to-end project that combines data processing + LLM agents + semantic ranking:
- Upload a CV (PDF/DOCX) → extract text → anonymize PII
- **Agent #1** generates job search strategies and iterates with a simple **feedback loop** when results are insufficient
- Retrieve job postings via **TheirStack** (structured job data)
- Rank jobs using **embeddings + cosine similarity** with a **dynamic threshold** derived from the strict “seed” round
- **Agent #2** tailors the CV to a specific job and returns structured, actionable suggestions

This repository is designed as a practical pipeline: clear modules, deterministic steps, and a UI that exposes the workflow.

---

## System workflow

### Phase 1: Ingestion & Sanitization
1. Upload CV (PDF/DOCX)
2. Extract raw text
3. Anonymize PII (email/phone/names/locations/URLs) before sending content to external LLM services

### Phase 2: Agentic Search Orchestration (with feedback)
1. **Strategy Analyst (Agent #1)** generates multiple strategies (strict / broad / creative)
2. The pipeline executes strategies and measures yield (how many clean results returned)
3. **Feedback loop**: low/zero-yield strategies are recorded and passed back to the agent to generate improved strategies (different keywords / relaxed filters)

### Phase 3: Semantic Ranking Engine
1. Convert each job to a compact text representation (title/company/location + a relevant description chunk)
2. Embed CV + jobs and compute **cosine similarity**
3. Compute a **dynamic threshold** from the strict seed round and filter noise
4. Return **Top-K** ranked jobs

### Phase 4: Resume Optimization
- **Resume Tailor (Agent #2)** compares CV vs a specific job description and returns:
  - tailored summary
  - improvement bullets
  - ATS-friendly keywords
  - gaps (what is missing for the role)

---

## Why these services

### Why OpenRouter
OpenRouter is used for **LLM agent calls** and (optionally) **embeddings**, via an OpenAI-compatible API surface.
- One integration pattern for chat + embeddings (configurable via env vars)
- Keys stay on the backend (no secrets in the frontend)
- Easy to swap models without rewriting pipeline code

> Note: If you prefer to run embeddings directly with OpenAI instead of OpenRouter, you can do that by changing the embedding client configuration. The pipeline logic stays the same.

### Why TheirStack
TheirStack is used as the job source (instead of scraping ATS pages):
- Structured fields (title/company/location/link/description) are easier to normalize and display
- More stable than scraping and less noisy than generic search results
- Supports query limits/filters to keep the pipeline deterministic (Top-K, time window, country filter)

---

## Tech stack

**Backend**
- FastAPI
- SQLite + SQLAlchemy (stores CV metadata + processed text)
- Presidio (PII detection + anonymization)
- spaCy (NER model used by Presidio NLP pipeline)
- OpenRouter (LLM + embeddings)
- TheirStack (job search API)

**Frontend**
- React (Vite)
- Vanilla CSS

---

## Project structure

```text
Job_Agents/
  Backend/
    main.py
    cv_parser.py
    agent_analyst.py
    agent_tailor.py
    job_search.py
    search_orchestrator.py
    ranker.py
    models.py
    schemas.py
  Frontend/
    src/
      App.jsx
      App.css
      index.css
      main.jsx
```

---

## Getting started

### Prerequisites
- Python 3.10+ (tested on 3.12)
- Node.js 18+

### Backend setup

```bash
cd Backend

python -m venv .venv
# mac/linux:
source .venv/bin/activate
# windows (powershell):
# .venv\Scripts\Activate.ps1

pip install -r requirements.txt

# Presidio NLP model (required in many environments)
python -m spacy download en_core_web_lg
```

### Environment variables (.env recommended)

Create `Backend/.env` (do NOT commit it):

```env
OPENROUTER_API_KEY=...
THEIRSTACK_API_KEY=...
EMBED_MODEL=text-embedding-3-small
TAILOR_MODEL=openai/gpt-4o-mini-2024-07-18
```

If you use `.env`, make sure the backend loads it (recommended):
- add `python-dotenv` to requirements
- call `load_dotenv()` at startup (see Notes below)

### Run backend

```bash
python -m uvicorn main:app --reload
```

Backend:
- http://127.0.0.1:8000
- Swagger docs: http://127.0.0.1:8000/docs

### Frontend setup

```bash
cd Frontend
npm install
npm run dev
```

Frontend:
- http://localhost:5173

---

## How to use

### Option A: Find jobs from CV
1. Upload CV in **CV Analyzer**
2. Choose `Top K`
3. Click **Analyze CV & Find Jobs**
4. Use the results table:
   - **Apply** opens the job URL
   - **Tailor** runs the Resume Tailor agent for that specific posting

### Option B: Tailor only
1. Paste Job Title + Job Description in **Resume Tailor**
2. (Optional) upload a CV for this step (otherwise it uses the last uploaded CV)
3. Click **Tailor Resume** to get suggestions in a modal

---

## API reference

Full API docs:
- http://127.0.0.1:8000/docs

Main routes used by the frontend:
- `POST /cv` — upload CV
- `POST /cv/parse` — parse + anonymize latest CV
- `POST /cv/search_jobs?top_k=...` — run agentic search + ranking pipeline
- `POST /cv/tailor_for_job` — run tailor agent for a specific job

Example payload:
```json
{
  "job_title": "Junior Data Analyst",
  "job_description": "..."
}
```

---

## Notes
- This project runs locally (localhost) by default and is designed to be easy to clone and run.
- API keys are not committed to the repo (use env vars / local `.env`).
- Job results are fetched and ranked live (no job history DB by default).

### Loading `.env` (recommended)
If you use a `.env` file, add this at the top of `Backend/main.py`:

```python
from dotenv import load_dotenv
load_dotenv()
```

---

## Screenshots (recommended)
Add two screenshots to make the repo instantly understandable:
- `docs/results.png` — ranked Top-K jobs table
- `docs/tailor.png` — resume tailoring modal output
