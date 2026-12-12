"""
Hiring outlook: a limited demand-side heuristic (ADR-9).

Score: competing demand (matches for the first, un-broadened query, recorded as
the baseline) gives 0-2 points, fresh postings add 1. 0-1 Favourable, 2 Competitive, 3 Hard to fill.
Candidate supply is never measured, so confidence is capped at Medium.
"""

from __future__ import annotations

from scout.analysis.confidence import confidence
from scout.config import Config
from scout.state import Analysis, Confidence, HiringOutlook, Outlook


def outlook(analysis: Analysis, config: Config) -> HiringOutlook:
    query, matches = analysis.baseline_query, analysis.baseline_matches
    n = analysis.unique_postings_analysed
    if not n or matches is None:
        return HiringOutlook(label=None, reason="Hiring outlook not available: no evidence to assess.")

    score = (matches >= config.outlook_demand_medium) + (matches >= config.outlook_demand_high)
    reason = f"{matches} search matches for '{query}' (not market size)"

    age = analysis.recency_days_median
    if age is None:
        reason += "; posting age unknown"
    else:
        score += age <= config.outlook_fresh_days
        reason += f"; median age of {n} analysed postings is {age:g} days"

    label = Outlook.HARD_TO_FILL if score >= 3 else Outlook.COMPETITIVE if score == 2 else Outlook.FAVOURABLE
    conf = confidence(n, config)
    return HiringOutlook(
        label=label,
        reason=reason + ".",
        confidence=Confidence.MEDIUM if conf == Confidence.HIGH else conf,
    )
