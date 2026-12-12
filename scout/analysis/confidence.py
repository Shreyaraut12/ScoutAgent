"""Per-metric confidence from the number of postings behind that metric (ADR-5)."""

from __future__ import annotations

from scout.config import Config
from scout.state import Confidence


def confidence(n: int, config: Config) -> Confidence:
    if n >= config.conf_high:
        return Confidence.HIGH
    if n >= config.conf_medium:
        return Confidence.MEDIUM
    return Confidence.LOW


def salary_confidence(salary, config) -> Confidence:
    """One level lower when a couple of employers supply most of the salaries."""
    level = confidence(salary.disclosed_count, config)
    if not salary.concentrated:
        return level
    return Confidence.MEDIUM if level == Confidence.HIGH else Confidence.LOW
