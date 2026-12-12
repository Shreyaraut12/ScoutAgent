"""Demand-side facts from the analysed postings: who is hiring and how recently."""

from __future__ import annotations

from datetime import datetime
from statistics import median
from typing import Iterable, Optional

from scout.state import LabeledCount, Posting


def top_employers(postings: Iterable[Posting], limit: int = 5) -> list[LabeledCount]:
    counts: dict[str, LabeledCount] = {}
    for posting in postings:
        name = (posting.company or "").strip()
        if not name:
            continue
        entry = counts.setdefault(name.lower(), LabeledCount(name=name, count=0))
        entry.count += 1
    return sorted(counts.values(), key=lambda e: (-e.count, e.name.lower()))[:limit]


def posting_created(posting: Posting) -> Optional[datetime]:
    """Timezone-aware creation time, or None if absent, unreadable or naive."""
    try:
        created = datetime.fromisoformat((posting.created or "").replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    return created if created.tzinfo else None


def posting_age_days(posting: Posting, now: datetime) -> Optional[int]:
    """Whole days since creation (for display); None if unknown or in the future."""
    created = posting_created(posting)
    return None if created is None or created > now else (now - created).days


def recency_days_median(postings: Iterable[Posting], now: datetime) -> Optional[float]:
    """Median age in days; postings with no readable date are skipped. `now` must
    be timezone-aware and is passed in so results are reproducible."""
    ages = [age for p in postings if (age := posting_age_days(p, now)) is not None]
    return median(ages) if ages else None
