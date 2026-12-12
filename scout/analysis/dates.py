"""The approved posting-date range: read it from the request, enforce it in Python."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Iterable, Optional

from scout.analysis.demand import posting_created
from scout.state import Posting

_UNIT_DAYS = {"day": 1, "week": 7, "month": 30}
_NUMBERS = dict(zip("a an one two three four five six seven eight nine ten eleven twelve".split(),
                    [1, 1, *range(1, 13)]))
_RANGE = re.compile(
    r"\b(?:last|past|previous|within)\s+(?:the\s+)?(?:(\d{1,3}|" + "|".join(_NUMBERS)
    + r")\s+)?(hour|day|week|month)s?\b", re.I)
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*"
# Wording that limits posting dates in a way this parser cannot turn into days.
_UNCLEAR = re.compile(
    rf"\b(?:since\s+(?:\d|{_MONTH}|last\b|yesterday|monday|tuesday|wednesday|thursday|friday)\w*(?:\s+\d+)?"
    rf"|after\s+(?:\d+|{_MONTH})|newer\s+than|older\s+than|today|yesterday|fortnight|quarter"
    r"|this\s+(?:week|month|year|quarter)|only\s+recent|(?:recent|latest)\s+(?:posting|job|listing|opening)s?"
    r"|(?:last|past|previous|within)\s+(?:\w+\s+){0,3}?(?:hour|day|week|month|year|quarter)s?|posted)\b", re.I)
_DEFAULT_ANSWERS = {"default", "no limit"}


def _days(match: re.Match) -> Optional[int]:
    word, unit = (match.group(1) or "1").lower(), match.group(2).lower()
    number = _NUMBERS.get(word) or int(word)
    if unit == "hour":
        return number // 24 if number and number % 24 == 0 else None
    return number * _UNIT_DAYS[unit] or None


def requested_range(texts: Iterable[str]) -> tuple[Optional[int], Optional[str]]:
    """`texts` newest first; the latest statement about dates wins. Returns
    (days, None), (None, None) if nothing was asked, or (None, unclear wording)."""
    for text in texts:
        if text.strip(" .!").lower() in _DEFAULT_ANSWERS:
            return None, None
        understood = list(_RANGE.finditer(text))
        unclear = [
            m for m in _UNCLEAR.finditer(text)
            if not any(m.start() < u.end() and u.start() < m.end() for u in understood)
            and not (understood and m.group().lower() == "posted")
        ]
        found = sorted(understood + unclear, key=lambda m: m.start())
        if found:
            last = found[-1]
            days = _days(last) if last.re is _RANGE else None
            return (days, None) if days else (None, last.group())
    return None, None


def requested_max_days(text: str) -> Optional[int]:
    """Days the user asked for ("last 2 weeks" -> 14), or None."""
    return requested_range([text])[0]


def split_by_age(
    postings: Iterable[Posting], days: int, now: datetime
) -> tuple[list[Posting], list[Posting]]:
    """(inside the range, outside it). Compared to the second: a posting that is
    undated, dated in the future or even slightly too old is outside."""
    oldest = now - timedelta(days=days)
    inside, outside = [], []
    for posting in postings:
        created = posting_created(posting)
        (inside if created and oldest <= created <= now else outside).append(posting)
    return inside, outside
