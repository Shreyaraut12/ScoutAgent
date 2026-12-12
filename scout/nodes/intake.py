"""
Parse the request. The LLM proposes; Python decides what is accepted:
a role or location the user never typed is discarded, never searched.
"""

from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel, Field

from scout.analysis.geography import resolve_location
from scout.analysis.relevance import mentions_place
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


# The model often answers with a country name instead of the 2-letter code.
_COUNTRY_CODES = {
    "australia": "au", "austria": "at", "belgium": "be", "brazil": "br", "canada": "ca",
    "switzerland": "ch", "germany": "de", "spain": "es", "france": "fr", "united kingdom": "gb",
    "great britain": "gb", "uk": "gb", "england": "gb", "india": "in", "italy": "it",
    "mexico": "mx", "netherlands": "nl", "new zealand": "nz", "poland": "pl", "singapore": "sg",
    "united states": "us", "united states of america": "us", "usa": "us", "south africa": "za",
}


def country_code(value: Optional[str]) -> Optional[str]:
    name = " ".join(re.findall(r"[a-z]+", (value or "").lower()))
    name = _COUNTRY_CODES.get(name, name)
    return name if name in COUNTRIES else None


def is_vague(answer: str) -> bool:
    return " ".join(re.findall(r"[a-z]+", answer.lower())) in _VAGUE


def role_is_broad(role: str) -> bool:
    words = [w.rstrip("s") for w in re.findall(r"[a-z]+", role.lower())]
    return len(words) == 1 and words[0] in _GENERIC_ROLES


def _role_was_given(role: str, text: str) -> bool:
    typed = re.findall(r"[a-z0-9+#]+", text.lower())
    return any(
        word.startswith(t[:4]) if len(t) >= 4 else word == t
        for word in re.findall(r"[a-z0-9+#]+", role.lower())
        if word not in {"senior", "junior", "sr", "jr"}
        for t in typed
    )


def accept(parsed: ParsedRequest, texts: list[str]) -> tuple[RoleQuery, list[str]]:
    """`texts` is what the user said, newest first. Return (accepted request,
    clarifying questions)."""
    user_text = "\n".join(texts)
    role = (parsed.role or "").strip() or None
    location = (parsed.location or "").strip() or None
    country = country_code(parsed.country)

    if role and not _role_was_given(role, user_text):
        role = None
    if location and not mentions_place(user_text, location):
        location = None
    several: list[str] = []
    pointed = bool(location)
    if location:
        location, several = resolve_location(texts, location, role or "")
    if not location:
        country = None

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
