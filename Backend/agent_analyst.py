import os
import json
from openai import OpenAI
from typing import List, Optional
from schemas import CVAnalysis

# define your api key
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
# model configurations
MODEL_NAME = os.getenv("MODEL_NAME", "openai/gpt-4o-mini-2024-07-18")

client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=OPENROUTER_API_KEY,
    # add headers
    default_headers={
        "HTTP-Referer": "http://localhost",
        "X-Title": "cv-analyzer",
    },
)


def analyze_cv(text: str, failed_queries: Optional[List[str]] = None) -> CVAnalysis:
    """
    llm get anonymized cv and return job search
    Args:
        text: cv anonymized text
        failed_queries: list of previous roles searched queries
    """

    # llm system prompt to act as an hr recruiter to analyze and define the search
    system_prompt = """
    You are an expert HR Tech Recruiter.
    Your goal is to configure 3 optimal search strategies for job search.
    Output valid JSON only matching the schema.
    """

    # defining the task
    user_prompt = f"""
    Resume Content:
    ---
    {text}
    ---

    TASK: Generate 3 distinct search strategies to find relevant jobs.

    IMPORTANT RULES (CRITICAL):
    - The 'query' MUST be a JOB TITLE only (2-6 words). Do NOT include skills/stack words.
      Good: "Junior Data Analyst", "Data Analyst Intern", "Entry Level Data Scientist"
      Bad:  "Data Analyst Python SQL", "Backend Intern FastAPI Docker", "Data Analyst Python SQL Excel"
    - Keep it simple and common. If you use a rare title -> it will return 0 results.
    - Locations must be only: "Tel Aviv" / "Israel" / "Remote".

    GUIDELINES FOR STRATEGIES:
    1. Strategy 1 (Strict): Best title match, recent jobs ('week' or '3days'), junior/intern filters.
    2. Strategy 2 (Broad): Wider scope (e.g., 'month'), still title-only, wider location ("Israel"), relevant titles (for "Data Analyst" BI,Product etc...)
    3. Strategy 3 (Creative): Adjacent titles or greater seniority, or "Remote", still title-only.

    ALLOWED FILTERS:
    - experience_filter: 'no_experience', 'internship', 'entry_level', or 'any'
    - date_filter: 'today', '3days', 'week', 'month'
    """

    # feedback if the previous searches didnt provide enough jobs
    if failed_queries:
        user_prompt += f"""
        \nPREVIOUS ATTEMPTS FAILED: 
        The following strategies were weak / got zero results:
        {json.dumps(failed_queries)}

        CORRECTION INSTRUCTIONS:
        - Do NOT use the exact same title again.
        - Use simpler / more common titles.
        - RELAX the filters (e.g. if you used 'week', switch to 'month').
        - If 'no_experience' yielded nothing, try 'entry_level' or 'any'.
        - If "Tel Aviv" yields little, switch to "Israel".
        """

    # output example to describe the desired output format
    user_prompt += """
    Output strictly valid JSON exactly like this structure:
    {
        "target_role": "Title",
        "skills": ["Skill1", "Skill2"],
        "years_of_experience": 0,
        "search_strategies": [
            { 
                "query": "Junior Data Analyst", 
                "location": "Tel Aviv", 
                "date_filter": "week", 
                "experience_filter": "entry_level" 
            },
            { 
                "query": "Data Analyst", 
                "location": "Israel", 
                "date_filter": "month", 
                "experience_filter": "any" 
            },
            { 
                "query": "Business Intelligence Analyst", 
                "location": "Remote", 
                "date_filter": "month", 
                "experience_filter": "any" 
            }
        ]
    }
    """

    try:
        print(f" Agent Analyst: Thinking... (Retry Mode: {bool(failed_queries)})")

        if not OPENROUTER_API_KEY:
            raise RuntimeError("Missing OPENROUTER_API_KEY")

        # send the request to the llm
        response = client.chat.completions.create(
            model=MODEL_NAME,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            response_format={"type": "json_object"}
        )

        # save the response
        content = response.choices[0].message.content
        data = json.loads(content)

        # cast the output to pydantic
        return CVAnalysis(**data)

    except Exception as e:
        print(f"Analyst Error: {e}")
        # return empty object if there is an error
        return CVAnalysis(
            target_role="Error",
            skills=[],
            years_of_experience=0,
            search_strategies=[]
        )

