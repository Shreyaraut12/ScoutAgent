"""Build the search plan. Location and country come only from the approved request."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from scout.analysis.dates import requested_max_days
from scout.nodes.deps import Deps
from scout.state import ScoutState, SearchPlan


class TitleVariants(BaseModel):
    """Alternative titles for exactly the same job."""
    titles: list[str] = Field(default_factory=list, description="at most 3 strict synonyms")


_ABBREVIATIONS = {
    "ml": "machine learning", "bi": "business intelligence", "qa": "quality assurance",
    "ai": "artificial intelligence", "front end": "frontend", "back end": "backend",
}
_SAME_HEAD = [{"engineer", "developer", "programmer"}]


def _title_words(title: str) -> list[str]:
    text = " ".join(re.findall(r"[a-z0-9+#]+", title.lower()))
    for short, full in _ABBREVIATIONS.items():
        text = re.sub(rf"\b{short}\b", full, text)
    return [w for w in text.split() if w not in {"senior", "junior", "sr", "jr"}]


def same_role(role: str, variant: str) -> bool:
    """A variant keeps every qualifier of the role and the same kind of job, so
    "Data Analyst" can never become "Data Engineer" or "Business Analyst"."""
    ours, theirs = _title_words(role), _title_words(variant)
    if not ours or not theirs:
        return False
    head, qualifiers = ours[-1], set(ours[:-1])
    heads = {head}
    if qualifiers:
        heads |= next((group for group in _SAME_HEAD if head in group), set())
    return theirs[-1] in heads and qualifiers <= set(theirs[:-1])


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

    asked = requested_max_days("\n".join([state["raw_request"], *state.get("answers", [])]))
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
