"""Widen by title or result page. Location is never changed (ADR-8)."""

from __future__ import annotations

from typing import Optional

from scout.config import Config
from scout.nodes.deps import Deps
from scout.nodes.fetch import query_key
from scout.state import ScoutState

MAX_BROADEN = 2  # hard ceiling; config can only lower it


def next_broader_query(state: ScoutState, config: Config) -> Optional[list]:
    """[title, page] still worth trying, or None when broadening must stop."""
    limit = min(config.max_broaden, MAX_BROADEN)
    if state.get("fetch_blocked") or state.get("retry_count", 0) >= limit:
        return None
    searched = set(state.get("searched", []))
    role, *variants = state["search_plan"].title_variants
    for title in variants:
        if query_key(title, 1) not in searched:
            return [title, 1]
    has_more = state.get("query_match_counts", {}).get(role, 0) > config.results_per_page
    if has_more and query_key(role, 2) not in searched:
        return [role, 2]
    return None


def broaden(state: ScoutState, deps: Deps) -> dict:
    what, page = next_broader_query(state, deps.config)
    attempt = state.get("retry_count", 0) + 1
    how = "the next page of results" if page > 1 else f"the title '{what}'"
    note = (f"Broadened search (attempt {attempt} of {MAX_BROADEN}) with {how}: only "
            f"{len(state.get('postings', []))} relevant postings. Location unchanged.")
    return {"next_query": [what, page], "retry_count": attempt,
            "run_notes": state.get("run_notes", []) + [note]}
