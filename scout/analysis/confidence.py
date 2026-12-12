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
