"""
Compensation statistics from employer-disclosed salaries only (ADR-6).

Predicted and unknown-source salaries are excluded. Low salaries are never dropped.
Each posting contributes one value: the midpoint of its stated range. A bound of 0
(or none) means "not stated", e.g. "up to X", so the other bound is used.
"""

from __future__ import annotations

import math
from statistics import mean, median, quantiles
from typing import Iterable

from scout.state import Posting, SalaryStats


# Shares of the disclosed salaries above which the median may be one firm's pay bands.
ONE_EMPLOYER, TWO_EMPLOYERS = 0.5, 0.75


def salary_stats(postings: Iterable[Posting], currency: str) -> SalaryStats:
    postings = list(postings)
    values: list[float] = []
    excluded = single_bound = 0
    employers: dict[str, list] = {}

    for p in postings:
        bounds = [b for b in (p.salary_min, p.salary_max)
                  if b is not None and math.isfinite(b) and b > 0]
        if not bounds:
            continue
        if p.salary_is_predicted:
            excluded += 1
            continue
        single_bound += len(bounds) == 1
        values.append(mean(bounds))
        name = (p.company or "").strip()
        employers.setdefault(name.lower() or f"?{p.id}", [name or "an unnamed employer", 0])[1] += 1

    ranked = sorted(employers.values(), key=lambda e: (-e[1], e[0].lower()))
    top = ranked[0] if ranked else (None, 0)
    top_two = sum(e[1] for e in ranked[:2])
    concentrated = len(values) > 1 and (
        top[1] / len(values) >= ONE_EMPLOYER or top_two / len(values) >= TWO_EMPLOYERS)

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
        employer_count=len(ranked),
        top_employer=top[0],
        top_employer_count=top[1],
        concentrated=concentrated,
    )
