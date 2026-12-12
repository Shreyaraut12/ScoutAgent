"""
Compensation statistics from employer-disclosed salaries only (ADR-6).

Predicted and unknown-source salaries are excluded. Low salaries are never dropped.
Each posting contributes one value: the midpoint of its stated range. A bound of 0
(or none) means "not stated", e.g. "up to X", so the other bound is used.
"""

from __future__ import annotations

from statistics import mean, median, quantiles
from typing import Iterable

from scout.state import Posting, SalaryStats


def salary_stats(postings: Iterable[Posting], currency: str) -> SalaryStats:
    postings = list(postings)
    values: list[float] = []
    excluded = single_bound = 0

    for p in postings:
        bounds = [b for b in (p.salary_min, p.salary_max) if b is not None and b > 0]
        if not bounds:
            continue
        if p.salary_is_predicted:
            excluded += 1
            continue
        single_bound += len(bounds) == 1
        values.append(mean(bounds))

    p25 = p75 = None
    if len(values) > 1:
        p25, _, p75 = quantiles(values, n=4, method="inclusive")

    return SalaryStats(
        currency=currency,
        disclosed_count=len(values),
        disclosure_rate=len(values) / len(postings) if postings else 0.0,
        median=median(values) if values else None,
        p25=p25,
        p75=p75,
        predicted_excluded=excluded,
        single_bound_count=single_bound,
    )
