"""
Typed state + Pydantic models — the project's shared vocabulary.

Two kinds of thing live here:
  * Pydantic models: the validated shapes of our data (parsed request, a job
    posting, the final brief). Pydantic also powers the LLM "structured output".
  * ScoutState: a TypedDict "clipboard" that every graph node reads and writes.

No business logic here — only *what valid data looks like*.
"""

from __future__ import annotations

import math
from enum import Enum
from typing import Optional, TypedDict

from pydantic import BaseModel, Field


# ── Controlled vocabularies (fixed label sets the brief must use) ────────────
class Confidence(str, Enum):
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class Outlook(str, Enum):
    FAVOURABLE = "Favourable"
    COMPETITIVE = "Competitive"
    HARD_TO_FILL = "Hard to fill"


# ── Request / plan ───────────────────────────────────────────────────────────
class RoleQuery(BaseModel):
    """The hiring request. It may be INCOMPLETE before clarification, so the
    essential fields are optional here. Completeness is checked explicitly at
    finalization via `missing_essentials()` — we never silently guess a value."""
    role: Optional[str] = None
    location: Optional[str] = None
    country: Optional[str] = None        # Adzuna code; resolved from location, NOT silently defaulted
    seniority: Optional[str] = None
    remote: Optional[bool] = None
    currency: Optional[str] = None

    def missing_essentials(self) -> list[str]:
        """Essential fields still empty (None or blank). [] means ready to search."""
        missing: list[str] = []
        for name in ("role", "location", "country"):
            val = getattr(self, name)
            if val is None or (isinstance(val, str) and not val.strip()):
                missing.append(name)
        return missing


class SearchPlan(BaseModel):
    """How we will query Adzuna (built only once the request is finalized)."""
    title_variants: list[str] = Field(min_length=1)
    location: str
    country: str
    max_days_old: Optional[int] = None
    date_range_fixed: bool = False        # the user set it
    target_postings: int = 50


# ── A single job posting (normalized from Adzuna) ────────────────────────────
class Posting(BaseModel):
    """One job posting. Keeps `id` + `redirect_url` for evidence traceability."""
    id: str
    title: str
    company: Optional[str] = None
    location: Optional[str] = None
    location_area: list[str] = Field(default_factory=list)  # country -> city
    description: Optional[str] = None
    salary_min: Optional[float] = None
    salary_max: Optional[float] = None
    salary_is_predicted: bool = True      # True => estimate or unknown source; excluded from stats
    created: Optional[str] = None
    redirect_url: Optional[str] = None    # source URL (evidence)
    category: Optional[str] = None
    contract_time: Optional[str] = None

    @classmethod
    def from_adzuna(cls, raw: dict) -> "Posting":
        """Map one raw Adzuna result dict onto our clean model."""
        def dig(d: object, *keys: str):
            cur = d
            for k in keys:
                if not isinstance(cur, dict):
                    return None
                cur = cur.get(k)
            return cur

        def finite(value):
            return None if isinstance(value, float) and not math.isfinite(value) else value

        smin, smax = finite(raw.get("salary_min")), finite(raw.get("salary_max"))
        flag = raw.get("salary_is_predicted")
        # Conservative handling: only an explicit "0" counts as employer-disclosed.
        # A missing/unexpected flag on a salaried posting is treated as PREDICTED,
        # so an uncertain salary is excluded from disclosed stats rather than polluting them.
        if smin is None and smax is None:
            predicted = False                      # no salary => flag is irrelevant
        else:
            predicted = str(flag).strip() != "0"

        return cls(
            id=str(raw.get("id", "")),
            title=raw.get("title") or "",
            company=dig(raw, "company", "display_name"),
            location=dig(raw, "location", "display_name"),
            location_area=dig(raw, "location", "area") or [],
            description=raw.get("description"),
            salary_min=smin,
            salary_max=smax,
            salary_is_predicted=predicted,
            created=raw.get("created"),
            redirect_url=raw.get("redirect_url"),
            category=dig(raw, "category", "label"),
            contract_time=raw.get("contract_time"),
        )


# ── Analysis results (all numbers computed in Python) ────────────────────────
class LabeledCount(BaseModel):
    """A name with a count — used for skills and top employers."""
    name: str
    count: int


class SalaryStats(BaseModel):
    currency: str
    period: str = "year"                  # verified: Adzuna salaries are annual
    disclosed_count: int = 0              # non-predicted salaries actually used
    disclosure_rate: float = 0.0          # share of analysed postings disclosing pay
    median: Optional[float] = None
    p25: Optional[float] = None
    p75: Optional[float] = None
    predicted_excluded: int = 0           # predicted OR unknown-source
    single_bound_count: int = 0           # used values with only one stated bound
    employer_count: int = 0               # distinct employers behind the used values
    top_employer: Optional[str] = None
    top_employer_count: int = 0
    concentrated: bool = False            # one or two employers dominate


class Insight(BaseModel):
    """One finding. Carries the evidence behind it."""
    text: str
    confidence: Confidence
    n_postings: int
    evidence_ids: list[str] = Field(default_factory=list)


class Recommendation(BaseModel):
    job_title: str
    salary_band: Optional[str] = None
    top_skills: list[str] = Field(default_factory=list)


class HiringOutlook(BaseModel):
    label: Optional[Outlook]              # None => not available
    reason: str
    confidence: Confidence = Confidence.LOW
    basis: str = "Demand-side heuristic only; candidate supply is unknown (supply not measured)."


class Analysis(BaseModel):
    skills_analysed: int = 0             # postings skills were read from
    unique_postings_analysed: int = 0
    query_match_counts: dict[str, int] = Field(default_factory=dict)  # per-query matches, NOT market size
    top_employers: list[LabeledCount] = Field(default_factory=list)
    recency_days_median: Optional[float] = None
    salary: Optional[SalaryStats] = None
    skills: list[LabeledCount] = Field(default_factory=list)
    skill_evidence: dict[str, list[str]] = Field(default_factory=dict)  # skill -> posting ids
    processed_posting_ids: list[str] = Field(default_factory=list)      # postings skills were read from
    baseline_query: Optional[str] = None      # the first, un-broadened query
    baseline_matches: Optional[int] = None    # its match count: the demand measure
    insights: list[Insight] = Field(default_factory=list)


# ── The final brief — exactly the five required sections ─────────────────────
class MarketBrief(BaseModel):
    summary: str
    insights: list[Insight]
    recommendations: Recommendation
    hiring_outlook: HiringOutlook
    run_notes: list[str]


# ── The graph "clipboard" ────────────────────────────────────────────────────
class ScoutState(TypedDict, total=False):
    """Shared state passed between graph nodes. total=False: nodes fill it in
    gradually, so a partial state is valid."""
    raw_request: str
    parsed: RoleQuery
    needs_clarification: bool
    questions: list[str]
    answers: list[str]
    transcript: list[str]                 # each question with its answer
    clarify_rounds: int
    unresolved: bool
    search_plan: SearchPlan
    next_query: list                      # [title, page, days] the fetch node runs next
    date_window: int                      # widest posting-date range searched
    stale_ids: set[str]                   # postings seen outside the range
    searched: list[str]                   # query keys already run
    fetch_blocked: str                    # error that stops further searching
    postings: list[Posting]
    seen_ids: set[str]
    query_match_counts: dict[str, int]
    baseline: tuple                       # (query label, matches) of the first search
    retrieved_at: list[str]               # when the job data used was fetched
    dropped_irrelevant: int
    retry_count: int
    api_calls_made: int
    llm_calls_made: int
    from_cache: bool
    analysis: Analysis
    brief: MarketBrief
    run_notes: list[str]
