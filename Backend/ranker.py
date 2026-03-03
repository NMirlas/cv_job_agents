import os
import math
from typing import List
from openai import OpenAI
from schemas import JobPosting

# key configurations
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
# embedding model configuration
EMBED_MODEL = os.getenv("EMBED_MODEL", "text-embedding-3-small")

client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=OPENROUTER_API_KEY,
    default_headers={
        "HTTP-Referer": "http://localhost",
        "X-Title": "cv-ranker",
    },
)


def _cosine(a: List[float], b: List[float]) -> float:
    """ cosine similarity between 2 vectors """
    if not a or not b or len(a) != len(b):
        return 0.0

    dot = 0.0
    na = 0.0
    nb = 0.0

    for i in range(len(a)):
        dot += a[i] * b[i]
        na += a[i] * a[i]
        nb += b[i] * b[i]

    if na == 0.0 or nb == 0.0:
        return 0.0

    return dot / (math.sqrt(na) * math.sqrt(nb))


def _embed(texts: List[str]) -> List[List[float]]:
    """ embed a list of texts """
    if not OPENROUTER_API_KEY:
        raise RuntimeError("Missing OPENROUTER_API_KEY (needed for embeddings)")

    # OpenAI SDK with openrouter supports embeddings endpoint the same way
    resp = client.embeddings.create(
        model=EMBED_MODEL,
        input=texts
    )
    return [d.embedding for d in resp.data]


def _pick_relevant_chunk(desc: str, max_len: int = 900) -> str:
    """
    job descriptions often start with "about us"
    we try to grab a more relevant chunk (requirements/responsibilities)
    fallback: take the middle relevant chunk
    """
    if not desc:
        return ""

    d = desc.strip()
    if len(d) <= max_len:
        return d

    # anchors we often see in job posts
    anchors = [
        "responsibilities",
        "what you'll do",
        "what you will do",
        "the role",
        "requirements",
        "qualifications",
        "what we're looking for",
        "you will",
        "must have",
        "nice to have",
    ]

    low = d.lower()

    for a in anchors:
        idx = low.find(a)
        if idx != -1:
            # take a window around the anchor
            start = max(0, idx - 150)
            end = min(len(d), start + max_len)
            return d[start:end].strip()

    # fallback: take the middle chunk
    mid = len(d) // 2
    start = max(0, mid - (max_len // 2))
    end = min(len(d), start + max_len)
    return d[start:end].strip()


def _job_to_text(job: JobPosting) -> str:
    """ how we represent a job for matching keep it short to be cheap and stable """
    title = job.title or ""
    company = job.company or ""
    loc = job.location or ""
    desc = job.description or ""

    # prefer a relevant chunk instead of always taking the beginning
    desc = _pick_relevant_chunk(desc, max_len=900)

    return f"TITLE: {title}\nCOMPANY: {company}\nLOCATION: {loc}\nDESC: {desc}".strip()


def rank_jobs(cv_text: str, jobs: List[JobPosting]) -> List[JobPosting]:
    """ returns jobs with score filled in sorted desc """
    if not jobs:
        return []

    job_texts = [_job_to_text(j) for j in jobs]

    # embed cv once and all jobs in batch
    vecs = _embed([cv_text] + job_texts)
    cv_vec = vecs[0]
    job_vecs = vecs[1:]

    scored: List[JobPosting] = []
    for j, v in zip(jobs, job_vecs):
        j.score = float(_cosine(cv_vec, v))
        scored.append(j)

    scored.sort(key=lambda x: x.score or 0.0, reverse=True)
    return scored


def dynamic_threshold(seed_ranked: List[JobPosting]) -> float:
    """
    seed round is the strict search
    we set a threshold based on the seed distribution

    rule:
    - if seed is empty then fallback 0.0
    - else  max(0.20, percentile-ish from top results)
    """
    if not seed_ranked:
        return 0.0

    scores = [j.score or 0.0 for j in seed_ranked if j.score is not None]
    if not scores:
        return 0.0

    scores.sort(reverse=True)

    # take top 5 or less and set threshold a bit under the worst of them
    top = scores[:5]
    base = min(top)

    # small margin so we still allow some new and different jobs
    th = base - 0.03

    # clamp to keep it relevant
    if th < 0.20:
        th = 0.20
    if th > 0.85:
        th = 0.85

    return float(th)


def filter_top_k(rank: List[JobPosting], top_k: int, threshold: float) -> List[JobPosting]:
    """ keep only jobs above threshold and return up to top_k """
    kept = [j for j in rank if (j.score or 0.0) >= threshold]
    return kept[:top_k]

def score_texts(a_text: str, b_text: str) -> float:
    """ helper for other endpoints (tailor etc) returns cosine similarity based on embeddings """
    if not a_text or not b_text:
        return 0.0

    vecs = _embed([a_text, b_text])
    return float(_cosine(vecs[0], vecs[1]))

