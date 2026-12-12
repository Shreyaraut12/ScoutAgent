"""
Parse the request. The LLM proposes; Python decides what is accepted:
a role or location the user never typed is discarded, never searched.
"""

from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel, Field

from scout.analysis.dates import requested_range
from scout.analysis.geography import (
    COUNTRY_CODES, countries_of, resolve_location, stated_countries,
)
from scout.analysis.relevance import mentions_place, role_is_supported
from scout.nodes.deps import Deps
from scout.state import RoleQuery, ScoutState
from scout.tools.adzuna import COUNTRIES


class ParsedRequest(BaseModel):
    """A hiring request, containing only what the user actually said."""
    role: Optional[str] = Field(None, description="job title without seniority words")
    location: Optional[str] = Field(None, description="city, region or country as the user gave it")
    country: Optional[str] = Field(None, description="2-letter code of the country the location is in")
    seniority: Optional[str] = None
    remote: Optional[bool] = None
    clarifying_question: Optional[str] = Field(
        None, description="ONE question, only if the role or location is too ambiguous to search"
    )


SYSTEM = (
    "Extract a hiring request. Never invent or assume a role or location the user did not give; "
    "leave the field empty instead. Put the job title (without seniority) in `role`. Derive "
    "`country` only when the location clearly belongs to one country."
)

_GENERIC_ROLES = {
    "engineer", "developer", "manager", "analyst", "consultant", "specialist",
    "associate", "designer", "executive", "officer", "lead",
}
_VAGUE = {
    "", "idk", "i dont know", "i don t know", "dont know", "not sure", "any", "anything",
    "anywhere", "whatever", "no idea", "n a", "na", "none", "no preference", "you decide", "skip",
    "both", "either", "all", "all of them",
}


def country_code(value: Optional[str]) -> Optional[str]:
    name = " ".join(re.findall(r"[a-z]+", (value or "").lower()))
    name = COUNTRY_CODES.get(name, name)
    return name if name in COUNTRIES else None


def is_vague(answer: str) -> bool:
    return " ".join(re.findall(r"[a-z]+", answer.lower())) in _VAGUE


def role_is_broad(role: str) -> bool:
    words = [w.rstrip("s") for w in re.findall(r"[a-z]+", role.lower())]
    return len(words) == 1 and words[0] in _GENERIC_ROLES


def _country(location: str, proposed: Optional[str], texts: list[str]) -> Optional[str]:
    """The country only if it agrees with the place the user wrote; else None, so
    the user is asked. The model alone never decides it."""
    possible = countries_of(location)
    stated = stated_countries(texts, COUNTRIES)
    if stated:
        code = next(iter(stated)) if len(stated) == 1 else None
        return code if code in COUNTRIES and (not possible or code in possible) else None
    return proposed if possible and proposed == possible[0] else None


def accept(parsed: ParsedRequest, texts: list[str]) -> tuple[RoleQuery, list[str]]:
    """`texts` is what the user said, newest first. Return (accepted request,
    clarifying questions)."""
    user_text = "\n".join(texts)
    role = (parsed.role or "").strip() or None
    location = (parsed.location or "").strip() or None
    country = country_code(parsed.country)

    if role and not role_is_supported(role, user_text):
        role = None
    if location and not mentions_place(user_text, location):
        location = None
    several: list[str] = []
    pointed = bool(location)
    if location:
        location, several = resolve_location(texts, location, role or "")
    country = _country(location, country, texts) if location else None
    _, unclear_date = requested_range(texts)

    query = RoleQuery(role=role, location=location, country=country,
                      seniority=parsed.seniority, remote=parsed.remote)

    questions = []
    if not role:
        questions.append("Which job title should I search for?")
    elif role_is_broad(role):
        questions.append(
            f"'{role}' is broad. Which kind (for example software, civil or sales)? "
            "Reply with the full job title."
        )
    if several:
        questions.append(
            f"You mentioned {' and '.join(several)}. Which single market should this search cover? "
            "(Run a separate search for the others.)"
        )
    elif not location and pointed:
        questions.append(
            "I could not tell the exact location from your wording. Which exact location should "
            "the search cover? (for example 'Austin, Texas')")
    elif not location:
        questions.append("Which city, region or country should the search cover?")
    elif not country:
        questions.append(
            f"Which country is '{location}' in? "
            f"Supported country codes: {', '.join(sorted(COUNTRIES))}."
        )
    if unclear_date:
        questions.append(
            f"I could not turn '{unclear_date}' into a date range. Which posting date range "
            "should I use? Reply like 'last 14 days', or 'default'.")
    if not questions and parsed.clarifying_question:
        questions.append(parsed.clarifying_question)
    return query, questions


def intake(state: ScoutState, deps: Deps) -> dict:
    request = state["raw_request"]
    parsed, used = deps.structured(
        ParsedRequest, [("system", SYSTEM), ("human", request)], state.get("llm_calls_made", 0)
    )
    notes = list(state.get("run_notes", []))
    if parsed is None:
        notes.append("The language model was unavailable while reading the request.")
    query, questions = accept(parsed or ParsedRequest(), [request])
    return {
        "parsed": query, "questions": questions, "needs_clarification": bool(questions),
        # with no calls left an answer could not be read, so do not ask
        "unresolved": bool(questions) and used >= deps.config.max_llm_calls,
        "llm_calls_made": used, "run_notes": notes,
    }
