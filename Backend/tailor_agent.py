import os
import json
from typing import Dict, Any

from openai import OpenAI


OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
MODEL_NAME = os.getenv("TAILOR_MODEL", "openai/gpt-4o-mini-2024-07-18")

client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=OPENROUTER_API_KEY,
    default_headers={
        "HTTP-Referer": "http://localhost",
        "X-Title": "resume-tailor",
    },
)


def tailor_resume(cv_text: str, job_title: str, job_description: str) -> Dict[str, Any]:
    """
    returns structured suggestions to better match CV -> specific job
    keep output strict JSON so frontend can render it easily
    """
    if not OPENROUTER_API_KEY:
        return {
            "ok": False,
            "error": "Missing OPENROUTER_API_KEY",
        }

    system_prompt = """
You are a practical resume coach.
You get an anonymized CV text + a job (title + description).
Your job: propose concrete improvements that are safe to apply, and keep it short and actionable.
Return valid JSON only.
"""

    user_prompt = f"""
CV (anonymized):
---
{cv_text}
---

Job Title:
{job_title}

Job Description:
---
{job_description}
---

TASK:
1) Give 6-10 bullet suggestions to improve the CV for this job.
2) Provide a short "tailored summary" (2-3 lines) the candidate can paste at the top.
3) Provide 10-20 keywords to include (ATS-friendly).
4) Provide 3 "missing gaps" (what the CV lacks for this role).

Return JSON exactly:
{{
  "ok": true,
  "tailored_summary": "...",
  "improvement_bullets": ["...", "..."],
  "keywords": ["...", "..."],
  "gaps": ["...", "..."]
}}
"""

    try:
        resp = client.chat.completions.create(
            model=MODEL_NAME,
            messages=[
                {"role": "system", "content": system_prompt.strip()},
                {"role": "user", "content": user_prompt.strip()},
            ],
            response_format={"type": "json_object"},
        )

        content = resp.choices[0].message.content or "{}"
        data = json.loads(content)
        data["ok"] = True
        return data

    except Exception as e:
        return {
            "ok": False,
            "error": f"Tailor Error: {e}",
        }