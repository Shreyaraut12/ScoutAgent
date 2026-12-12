"""Deduplicate by Adzuna id only: distinct openings may share title and company (ADR-7)."""

from __future__ import annotations

from typing import Iterable

from scout.state import Posting


def dedupe(
    postings: Iterable[Posting], seen_ids: Iterable[str] = ()
) -> tuple[list[Posting], set[str]]:
    """Return (postings not seen before, updated seen ids). Postings without an id
    cannot be cited as evidence and are dropped."""
    seen = set(seen_ids)
    unique = []
    for posting in postings:
        if posting.id and posting.id not in seen:
            seen.add(posting.id)
            unique.append(posting)
    return unique, seen
