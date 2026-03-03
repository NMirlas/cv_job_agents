import os
import re
from typing import List, Dict, Optional, Tuple
import requests
from schemas import JobPosting, SearchQuery


# keys configurations
THEIRSTACK_API_KEY = os.getenv("THEIRSTACK_API_KEY", "")
# theirstack api configurations
THEIRSTACK_URL = "https://api.theirstack.com/v1/jobs/search"

REQUEST_TIMEOUT = float(os.getenv("REQUEST_TIMEOUT", "10"))
DEFAULT_LIMIT = int(os.getenv("DEFAULT_LIMIT", "10"))

# generic pages we want to avoid
GENERIC_TITLE_MARKERS = [
    "jobs at", "careers", "open positions", "job openings", "join us", "we're hiring"
]

# non-job markers (courses, trainings, etc.)
NON_JOB_TITLE_MARKERS = [
    "course", "bootcamp", "training", "program", "academy", "certification",
    "קורס", "הכשרה", "השתלמות", "לימודים", "תוכנית", "תכנית", "אקדמיה"
]

NON_JOB_URL_TOKENS = [
    "course", "courses", "bootcamp", "training", "academy", "learn",
    "program", "certification", "school"
]


def _date_filter_to_max_age_days(date_filter: str) -> int:
    """ map our enums to TheirStack posted_at_max_age_days """
    mapping = {
        "today": 0,
        "3days": 2,
        "week": 7,
        "month": 30,
        "any": 60,
    }
    return mapping.get(date_filter or "month", 30)


def _experience_to_seniority(experience_filter: str) -> Optional[List[str]]:
    """
    TheirStack validation is strict
    allowed: c_level, staff, senior, junior, mid_level
    so we map our enums to their list
    """
    if experience_filter == "internship":
        # theirstack doesn't have intern in this field
        return None

    if experience_filter in ("no_experience", "entry_level"):
        return ["junior"]

    return None


def _location_to_country_code(location: str) -> Optional[str]:
    """ minimal mapping if user is searching Tel Aviv / Israel -> IL """
    loc = (location or "").strip().lower()

    if not loc:
        return None

    if "israel" in loc or "tel aviv" in loc or "tel-aviv" in loc:
        return "IL"

    return None


def _is_generic_title(title: str) -> bool:
    t = (title or "").strip().lower()
    if not t:
        return True
    return any(m in t for m in GENERIC_TITLE_MARKERS)


def _looks_like_course(title: str) -> bool:
    """ check if the title is for a course,training,bootcamp etc... """
    t = (title or "").strip().lower()
    if not t:
        return True
    return any(x in t for x in NON_JOB_TITLE_MARKERS)


def _url_looks_like_course(link: str) -> bool:
    """ check if the job posting url is for a course,training,bootcamp etc... """
    if not link:
        return False
    low = link.lower()
    return any(tok in low for tok in NON_JOB_URL_TOKENS)


def _basic_title_match(query: str, title: str) -> bool:
    """ cheap relevance gate: at least one meaningful token from query appears in the title """
    q = (query or "").strip().lower()
    if not q:
        return True

    tokens = [x for x in re.split(r"\s+", q) if len(x) >= 3]
    t = (title or "").lower()

    return any(tok in t for tok in tokens)


def _theirstack_request(strategy: SearchQuery, limit: int, country_code: Optional[str] = None) -> Dict:
    """
    build request payload for TheirStack request
    country_code is important to keep results in IL (even when Remote to return relevant Remote positions)
    """
    payload: Dict = {
        "limit": limit,
        "posted_at_max_age_days": _date_filter_to_max_age_days(strategy.date_filter),
        "job_title_or": [strategy.query],
    }

    # country filter
    cc = (country_code or "").strip().upper() if country_code else None
    if not cc:
        cc = _location_to_country_code(strategy.location)

    if cc:
        payload["job_country_code_or"] = [cc]

    # remote toggle
    if (strategy.location or "").strip().lower() == "remote":
        payload["remote"] = True

    # seniority (junior, mid, etc...)
    seniority = _experience_to_seniority(strategy.experience_filter)
    if seniority:
        payload["job_seniority_or"] = seniority

    return payload


def _normalize_theirstack_job(raw: Dict, fallback_location: str) -> JobPosting:
    """
    normalize the job posting for simpler ui table
    return: normalized job posting
    """
    title = raw.get("job_title") or raw.get("title") or "Unknown Role"
    company = raw.get("company") or (raw.get("company_object") or {}).get("name") or "Unknown"

    # prefer final_url (usually ATS), else url
    link = raw.get("final_url") or raw.get("url") or None

    location = raw.get("location") or raw.get("short_location") or raw.get("long_location") or fallback_location
    date_posted = raw.get("date_posted")

    desc = raw.get("description") or ""
    if desc and len(desc) > 600:
        desc = desc[:600] + "..."

    return JobPosting(
        title=title,
        company=company,
        location=location,
        link=link,
        date_posted=date_posted,
        source="TheirStack",
        description=desc or None,
        score=None,
        strategy_idx=None,
    )


def search_jobs_with_meta(strategy: SearchQuery,limit: int = DEFAULT_LIMIT,country_code: Optional[str] = "IL") -> Tuple[List[JobPosting], Dict]:
    """
    main search from theirstack API
    returns: (jobs, meta) so orchestrator can give feedback to the agent
    """
    meta: Dict = {
        "engine": "theirstack",
        "limit": limit,
        "query": strategy.query,
        "location": strategy.location,
        "date_filter": strategy.date_filter,
        "experience_filter": strategy.experience_filter,
        "country_code": country_code,
    }

    if not THEIRSTACK_API_KEY:
        meta["theirstack_error"] = "Missing THEIRSTACK_API_KEY"
        return [], meta

    payload = _theirstack_request(strategy, limit=limit, country_code=country_code)

    try:
        r = requests.post(
            THEIRSTACK_URL,
            json=payload,
            timeout=REQUEST_TIMEOUT,
            headers={
                "Authorization": f"Bearer {THEIRSTACK_API_KEY}",
                "Content-Type": "application/json",
            },
        )

        if r.status_code >= 400:
            meta["theirstack_error"] = f"HTTP {r.status_code}: {r.text[:200]}"
            return [], meta

        data = r.json() or {}
        raw_jobs = data.get("data", []) or []
        meta["raw_count"] = len(raw_jobs)

        # normalize + basic cleanup
        clean: List[JobPosting] = []
        skipped_generic = 0
        skipped_non_job = 0
        skipped_mismatch = 0
        skipped_missing_link = 0

        for raw in raw_jobs:
            title = raw.get("job_title") or raw.get("title") or ""
            link = raw.get("final_url") or raw.get("url") or ""

            if _is_generic_title(title):
                skipped_generic += 1
                continue

            # filter out courses,trainings, etc...
            if _looks_like_course(title) or _url_looks_like_course(link):
                skipped_non_job += 1
                continue

            if not _basic_title_match(strategy.query, title):
                skipped_mismatch += 1
                continue

            if not link:
                skipped_missing_link += 1
                continue

            clean.append(_normalize_theirstack_job(raw, fallback_location=strategy.location))

        # unique by link
        uniq: Dict[str, JobPosting] = {}
        for j in clean:
            if j.link and j.link not in uniq:
                uniq[j.link] = j

        jobs = list(uniq.values())

        meta["unique_count"] = len(jobs)
        meta["skipped"] = {
            "generic": skipped_generic,
            "non_job": skipped_non_job,
            "title_mismatch": skipped_mismatch,
            "missing_link": skipped_missing_link,
        }
        meta["sample_titles"] = [j.title for j in jobs[:5]]

        return jobs, meta

    except Exception as e:
        meta["theirstack_error"] = f"Exception: {e}"
        return [], meta


def search_jobs(strategy: SearchQuery) -> List[JobPosting]:
    """
    keep backward compatibility: orchestrator expects List[JobPosting].
    """
    jobs, meta = search_jobs_with_meta(strategy, limit=DEFAULT_LIMIT, country_code="IL")
    print(f"meta: {meta}")
    return jobs
