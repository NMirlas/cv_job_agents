# schemas.py
from pydantic import BaseModel
from typing import List, Optional, Literal


# strict filters (simple)
DateFilter = Literal["today", "3days", "week", "month", "any"]
ExperienceFilter = Literal["no_experience", "internship", "entry_level", "any"]


class SearchQuery(BaseModel):
    """
    single search strategy.
    query is job title only (not skills).
    """
    query: str
    location: str
    date_filter: DateFilter = "month"
    experience_filter: ExperienceFilter = "any"


class CVAnalysis(BaseModel):
    """
    agent output.
    """
    target_role: str
    skills: List[str]
    years_of_experience: int = 0
    search_strategies: List[SearchQuery]


class JobPosting(BaseModel):
    """
    normalized job object (what we return to the user).
    """
    title: str
    company: str
    location: str
    link: Optional[str] = None
    date_posted: Optional[str] = None
    source: str = "TheirStack"
    description: Optional[str] = None

    # later: ranking fields (we'll add in step 3)
    score: Optional[float] = None
    strategy_idx: Optional[int] = None


class TailorJobRequest(BaseModel):
    job_title: str
    job_description: str