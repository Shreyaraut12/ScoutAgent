"""Server-side settings, read from the environment or Streamlit secrets."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

LIVE_KEYS = ("GROQ_API_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY")


@dataclass(frozen=True)
class AppSettings:
    configured: bool    # all provider keys are present
    max_runs: int       # research runs allowed per server process


def load_settings(env: Mapping[str, str]) -> AppSettings:
    configured = all((env.get(key) or "").strip() for key in LIVE_KEYS)
    try:
        max_runs = max(int(env.get("SCOUT_APP_MAX_RUNS") or 3), 0)
    except ValueError:
        max_runs = 3
    return AppSettings(configured=configured, max_runs=max_runs)
