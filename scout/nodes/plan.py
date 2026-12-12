"""Build the search plan. Location and country come only from the approved request."""

from __future__ import annotations

from pydantic import BaseModel, Field

from scout.analysis.dates import requested_range
from scout.analysis.relevance import title_tokens
from scout.nodes.deps import Deps
from scout.state import ScoutState, SearchPlan


class TitleVariants(BaseModel):
    """Alternative titles for exactly the same job."""
    titles: list[str] = Field(default_factory=list, description="at most 3 strict synonyms")


# Words a synonym may add without naming a different specialism.
_NEUTRAL = {"analytic", "analysi", "reporting", "insight", "application"}
_SAME_HEAD = [{"engineer", "developer", "programmer"}]


def same_role(role: str, variant: str) -> bool:
    """A variant keeps every qualifier of the role and the same kind of job, so
    "Data Analyst" can never become "Data Engineer" or "Data Science Analyst"."""
    ours, theirs = title_tokens(role), title_tokens(variant)
    if not ours or not theirs:
        return False
    head, qualifiers = ours[-1], set(ours[:-1])
    heads = {head}
    if qualifiers:
        heads |= next((group for group in _SAME_HEAD if head in group), set())
    added = set(theirs[:-1]) - qualifiers
    return theirs[-1] in heads and qualifiers <= set(theirs[:-1]) and added <= _NEUTRAL


def plan_search(state: ScoutState, deps: Deps) -> dict:
    query = state["parsed"]
    proposed, used = deps.structured(
        TitleVariants,
        [("system", "List up to 3 other job titles employers use for exactly this job."),
         ("human", query.role)],
        state.get("llm_calls_made", 0),
        reserve=2,  # skills + summary
    )
    titles = [query.role]
    for title in (proposed.titles if proposed else []):
        if same_role(query.role, title) and title.lower() not in {t.lower() for t in titles}:
            titles.append(title)

    asked, _ = requested_range([*reversed(state.get("answers", [])), state["raw_request"]])
    days = asked or deps.config.max_days_old
    plan = SearchPlan(
        max_days_old=days, date_range_fixed=bool(asked),
        title_variants=titles[:4], location=query.location, country=query.country,
        target_postings=deps.config.enough_postings,
    )
    notes = state.get("run_notes", []) + [
        f"Approved search scope: '{query.location}' ({query.country}). It is never widened.",
        f"Date range: postings from the last {days} days "
        + ("(as you asked; it will not be widened)." if asked else "(default)."),
    ]
    if query.remote:
        notes.append("Remote preference is recorded but postings are not filtered by it.")
    return {"search_plan": plan, "next_query": [query.role, 1, days], "date_window": days,
            "llm_calls_made": used,
            "run_notes": notes}
