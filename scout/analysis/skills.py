"""Tally skills the LLM extracted per posting: each skill counts once per posting."""

from __future__ import annotations

from typing import Iterable

from scout.state import LabeledCount

_ALIASES = {
    "postgres": "postgresql", "powerbi": "power bi", "microsoft power bi": "power bi",
    "ms excel": "excel", "microsoft excel": "excel", "amazon web services": "aws",
    "k8s": "kubernetes", "js": "javascript", "ml": "machine learning",
}


def _normalise(skill: str) -> str:
    name = " ".join(skill.lower().split())
    return _ALIASES.get(name, name)


def skill_evidence(
    extractions: Iterable[tuple[str, list[str]]], known_ids: set[str]
) -> dict[str, list[str]]:
    """skill -> sorted ids of the postings naming it. Ids we did not analyse are
    ignored, so a hallucinated id can never become evidence."""
    found: dict[str, set[str]] = {}
    for posting_id, skills in extractions:
        if posting_id not in known_ids:
            continue
        for skill in map(_normalise, skills):
            if skill:
                found.setdefault(skill, set()).add(posting_id)
    return {skill: sorted(ids) for skill, ids in found.items()}


def merge_skills(
    extractions: Iterable[tuple[str, list[str]]], known_ids: set[str]
) -> list[LabeledCount]:
    """Counts, most common first (ties alphabetical)."""
    evidence = skill_evidence(extractions, known_ids)
    return [
        LabeledCount(name=name, count=len(ids))
        for name, ids in sorted(evidence.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    ]
