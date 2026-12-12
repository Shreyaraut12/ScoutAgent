"""
One search per visit. The model calls the `search_jobs` tool; Python holds it to
the approved titles and location before anything runs, then dedupes and filters.
"""

from __future__ import annotations

from dataclasses import replace

from scout.analysis.dates import split_by_age
from scout.analysis.dedup import dedupe
from scout.analysis.relevance import filter_relevant, same_place
from scout.llm import rate_limit_wait
from scout.nodes.deps import Deps
from scout.state import ScoutState
from scout.tools.adzuna import make_search_jobs_tool

BLOCKING_ERRORS = {"quota_exhausted", "auth_failed", "run_budget", "total_budget", "missing_keys",
                   "cache_error"}


def query_key(what: str, page: int, days: int) -> str:
    return f"{what.lower()}|{page}|{days}"


def count_key(what: str, days: int) -> str:
    return f"{what} (last {days} days)"


def _ask_model(deps: Deps, tool, allowed: list[str], where: str, country: str, used: int):
    """Returns (tool args proposed by the model or None, calls used)."""
    if used >= deps.config.max_llm_calls - 2:  # keep calls for skills + summary
        return None, used
    prompt = [
        ("system", "Call search_jobs exactly once, using one of the allowed titles and the "
                   "given location and country unchanged."),
        ("human", f"Allowed titles: {allowed}\nLocation: {where}\nCountry: {country}"),
    ]
    for attempt in range(2):
        used += 1
        try:
            message = deps.make_llm(deps.config).bind_tools([tool]).invoke(prompt)
            call = next(c for c in message.tool_calls if c["name"] == tool.name)
            return call["args"], used
        except Exception as error:  # no usable tool call: the planned query runs instead
            wait = rate_limit_wait(error)
            if wait is None or attempt or used >= deps.config.max_llm_calls - 2:
                break
            deps.sleep(wait)
    return None, used


def fetch_postings(state: ScoutState, deps: Deps) -> dict:
    plan = state["search_plan"]
    what, page, days = state["next_query"]
    searched = state.get("searched", [])
    where = plan.location.split(",")[0].strip()  # relevance checks the full location
    api_used = state.get("api_calls_made", 0)

    provider = deps.make_provider(
        replace(deps.config, max_api_calls=max(deps.config.max_api_calls - api_used, 0))
    )
    tool = make_search_jobs_tool(provider, max_days_old=days, page=page)

    allowed = [what]
    if what in plan.title_variants[1:]:  # broadening: the model may pick any unused variant
        allowed = [t for t in plan.title_variants[1:] if query_key(t, 1, days) not in searched]
    args, llm_used = _ask_model(
        deps, tool, allowed, where, plan.country, state.get("llm_calls_made", 0)
    )

    notes = list(state.get("run_notes", []))
    chosen_by = "planned query; the model made no usable tool call"
    if args is not None:
        proposed_what = str(args.get("what", "")).strip().lower()
        title = next((t for t in allowed if t.lower() == proposed_what), None)
        proposed_where = str(args.get("where", ""))
        in_scope = (
            (same_place(proposed_where, where) or same_place(proposed_where, plan.location))
            and str(args.get("country", "")).strip().lower() == plan.country
        )
        if title and in_scope:
            what, chosen_by = title, "chosen by the model"
        else:
            chosen_by = "approved values"
            notes.append(
                "The model proposed a search outside the approved title or location; "
                "the approved values were used instead."
            )

    message = tool.invoke({
        "type": "tool_call", "id": f"search-{len(searched)}", "name": tool.name,
        "args": {"what": what, "where": where, "country": plan.country},
    })
    result = message.artifact

    update: dict = {
        "searched": searched + [query_key(what, page, days)],
        "api_calls_made": api_used + result.api_calls,
        "llm_calls_made": llm_used,
        "run_notes": notes,
    }
    label = f"'{what}' in '{where}', last {days} days" + (f", page {page}" if page > 1 else "")
    if result.error:
        notes.append(f"Search {label} failed: {result.error}.")
        if result.error in BLOCKING_ERRORS:
            update["fetch_blocked"] = result.error
        return update

    # date first: a posting outside today's range must stay eligible if the range widens
    recent, stale = split_by_age(result.postings, days, deps.now())
    unique, seen = dedupe(recent, state.get("seen_ids", set()))
    kept, dropped = filter_relevant(unique, state["parsed"], plan.title_variants)
    counts = dict(state.get("query_match_counts", {}))
    if (result.match_count is not None and "baseline" not in state and page == 1
            and what == plan.title_variants[0] and days == plan.max_days_old):
        update["baseline"] = (count_key(what, days), result.match_count)
    fetched = list(state.get("retrieved_at", []))
    if result.retrieved_at and result.retrieved_at not in fetched:
        fetched.append(result.retrieved_at)
    update["retrieved_at"] = fetched
    if result.match_count is not None:
        counts.setdefault(count_key(what, days), result.match_count)
    notes.append(
        f"Searched {label} ({chosen_by}) from {'cache' if result.from_cache else 'live'} data "
        f"retrieved {(result.retrieved_at or 'at an unknown time')[:10]}: "
        f"{len(result.postings)} returned, {len(kept)} new relevant, {dropped} irrelevant, "
        f"{len(stale)} outside the date range."
    )
    if result.stale:
        notes.append(f"Cached data for '{what}' is older than {deps.config.cache_ttl_hours} hours "
                     f"(retrieved {result.retrieved_at[:10]}): newer postings are missing and match "
                     "counts date from then.")
    if result.cache_failed:
        notes.append("Search results could not be saved to the local cache.")
    update.update(
        postings=state.get("postings", []) + kept,
        seen_ids=seen,
        stale_ids=state.get("stale_ids", set()) | {p.id for p in stale},
        dropped_irrelevant=state.get("dropped_irrelevant", 0) + dropped,
        query_match_counts=counts,
        from_cache=state.get("from_cache", True) and result.from_cache,
    )
    return update
