"""
Configurable budgets and thresholds — one place to tune the agent.

Every value has a safe default and can be overridden by an environment variable,
so we can tighten budgets (e.g. to protect the 25-call Adzuna test quota) without
touching code. `Config.from_env()` reads the environment at call time.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


def _int_env(name: str, default: int) -> int:
    """Read an int env var; fall back to default if unset or malformed."""
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Config:
    # ── budgets (retries count against these) ──
    max_api_calls: int = 8          # hard cap on live Adzuna calls per run
    max_total_api_calls: int = 20   # live Adzuna calls across ALL runs (test quota is 25)
    max_llm_calls: int = 16         # hard cap per run; spare calls cover rate-limit retries
    # ── search sizing ──
    enough_postings: int = 50       # target; at/above this we stop fetching
    floor_postings: int = 25        # below this we broaden
    max_broaden: int = 2            # broaden attempts
    max_clarify_rounds: int = 1     # extra clarify re-asks after the first
    results_per_page: int = 50      # Adzuna page size
    skill_batch_size: int = 15      # postings per skill-extraction LLM call
    max_days_old: int = 30          # default posting-date range
    widened_days: tuple = (90, 180)  # date-broadening steps, if the user set no range
    cache_ttl_hours: int = 24       # older cached searches are refetched (not in --cached-only)
    # ── confidence thresholds (postings behind a claim) ──
    conf_high: int = 30
    conf_medium: int = 10
    # ── outlook heuristic (judgement calls, not market benchmarks) ──
    outlook_demand_medium: int = 100   # query matches
    outlook_demand_high: int = 1000
    outlook_fresh_days: int = 14       # median posting age at or below this is "fresh"
    # ── models ──
    groq_model: str = "openai/gpt-oss-120b"
    groq_fallback_model: str = "openai/gpt-oss-20b"

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            max_api_calls=_int_env("SCOUT_MAX_API_CALLS", 8),
            max_total_api_calls=_int_env("SCOUT_MAX_TOTAL_API_CALLS", 20),
            max_llm_calls=_int_env("SCOUT_MAX_LLM_CALLS", 16),
            enough_postings=_int_env("SCOUT_ENOUGH", 50),
            floor_postings=_int_env("SCOUT_FLOOR", 25),
            max_broaden=_int_env("SCOUT_MAX_BROADEN", 2),
            max_clarify_rounds=_int_env("SCOUT_MAX_CLARIFY", 1),
            results_per_page=_int_env("SCOUT_RPP", 50),
            skill_batch_size=_int_env("SCOUT_SKILL_BATCH", 15),
            max_days_old=_int_env("SCOUT_MAX_DAYS_OLD", 30),
            cache_ttl_hours=_int_env("SCOUT_CACHE_TTL_HOURS", 24),
            conf_high=_int_env("SCOUT_CONF_HIGH", 30),
            conf_medium=_int_env("SCOUT_CONF_MEDIUM", 10),
            outlook_demand_medium=_int_env("SCOUT_DEMAND_MEDIUM", 100),
            outlook_demand_high=_int_env("SCOUT_DEMAND_HIGH", 1000),
            outlook_fresh_days=_int_env("SCOUT_FRESH_DAYS", 14),
            groq_model=os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b",
            groq_fallback_model=os.getenv("GROQ_FALLBACK_MODEL") or "openai/gpt-oss-20b",
        )
