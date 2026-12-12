"""Widen by title or result page. Location is never changed (ADR-8)."""

from __future__ import annotations

from typing import Optional

from scout.config import Config
from scout.nodes.deps import Deps
from scout.nodes.fetch import count_key, query_key
from scout.state import ScoutState

MAX_BROADEN = 2  # hard ceiling; config can only lower it


def next_broader_query(state: ScoutState, config: Config) -> Optional[list]:
    """[title, page, days] still worth trying, or None when broadening must stop.

    First try more of the same range (another title, then the next page); the last
    retry is kept for widening the dates, unless the user fixed the range."""
    retries = state.get("retry_count", 0)
    if state.get("fetch_blocked") or retries >= min(config.max_broaden, MAX_BROADEN):
        return None
    searched = set(state.get("searched", []))
    plan, days = state["search_plan"], state["date_window"]
    role, *variants = plan.title_variants

    same_range = next(
        ([t, 1, days] for t in variants if query_key(t, 1, days) not in searched), None)
    total = state.get("query_match_counts", {}).get(count_key(role, days), 0)
    if not same_range and total > config.results_per_page and query_key(role, 2, days) not in searched:
        same_range = [role, 2, days]
    wider = None if plan.date_range_fixed else next(
        (d for d in config.widened_days if d > days), None)

    if wider and (retries >= 1 or not same_range):
        return [role, 1, wider]
    return same_range


def broaden(state: ScoutState, deps: Deps) -> dict:
    what, page, days = next_broader_query(state, deps.config)
    attempt = state.get("retry_count", 0) + 1
    found = len(state.get("postings", []))
    if days > state["date_window"]:
        how = f"Widened the date range to the last {days} days"
    elif page > 1:
        how = "Broadened to the next page of results"
    else:
        how = f"Broadened to the title '{what}'"
    note = (f"{how} (attempt {attempt} of {MAX_BROADEN}): only {found} relevant postings. "
            "Location unchanged.")
    return {"next_query": [what, page, days], "date_window": days, "retry_count": attempt,
            "run_notes": state.get("run_notes", []) + [note]}
