"""The approved posting-date range: read it from the request, enforce it in Python."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Iterable, Optional

from scout.analysis.demand import posting_age_days
from scout.state import Posting

_UNIT_DAYS = {"day": 1, "week": 7, "month": 30}
_RANGE = re.compile(
    r"\b(?:last|past|previous|within)\s+(?:the\s+)?(?:(\d{1,3})\s*)?(day|week|month)s?\b", re.I
)


def requested_max_days(text: str) -> Optional[int]:
    """Days the user asked for ("last 2 weeks" -> 14), or None."""
    match = _RANGE.search(text)
    if not match:
        return None
    return int(match.group(1) or 1) * _UNIT_DAYS[match.group(2).lower()] or None


def split_by_age(
    postings: Iterable[Posting], days: int, now: datetime
) -> tuple[list[Posting], list[Posting]]:
    """(inside the range, outside it). A posting with no readable date cannot be
    shown to be recent, so it is outside."""
    inside, outside = [], []
    for posting in postings:
        age = posting_age_days(posting, now)
        (inside if age is not None and age <= days else outside).append(posting)
    return inside, outside
