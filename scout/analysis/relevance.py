"""
Keep only postings that match the requested role AND location (ADR-14).

Deliberately strict: a posting we cannot verify is dropped and counted, so the
filter can never widen the user's search (ADR-8).
"""

from __future__ import annotations

import re
from typing import Iterable

from scout.state import Posting, RoleQuery

# Only unambiguous seniority words. "Associate", "lead" or "staff" can be part of a role.
_SENIORITY = {"senior", "sr", "junior", "jr"}

_PLACE_ALIASES = {
    "bengaluru": "bangalore", "bombay": "mumbai", "gurugram": "gurgaon",
    "new york city": "new york",
    "usa": "us", "united states": "us", "united states of america": "us",
    "united kingdom": "uk", "great britain": "uk", "gb": "uk",
}

_US_STATES = dict(
    pair.split(":") for pair in (
        "al:alabama,ak:alaska,az:arizona,ar:arkansas,ca:california,co:colorado,ct:connecticut,"
        "de:delaware,fl:florida,ga:georgia,hi:hawaii,id:idaho,il:illinois,in:indiana,ia:iowa,"
        "ks:kansas,ky:kentucky,la:louisiana,me:maine,md:maryland,ma:massachusetts,mi:michigan,"
        "mn:minnesota,ms:mississippi,mo:missouri,mt:montana,ne:nebraska,nv:nevada,"
        "nh:new hampshire,nj:new jersey,nm:new mexico,ny:new york,nc:north carolina,"
        "nd:north dakota,oh:ohio,ok:oklahoma,or:oregon,pa:pennsylvania,ri:rhode island,"
        "sc:south carolina,sd:south dakota,tn:tennessee,tx:texas,ut:utah,vt:vermont,"
        "va:virginia,wa:washington,wv:west virginia,wi:wisconsin,wy:wyoming"
    ).split(",")
)


def _words(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9+#]+", text.lower())
    # crude plural folding, applied to both sides
    return {w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words}


def _role_words(role: str) -> set[str]:
    words = _words(role)
    return words - _SENIORITY or words


def _place(text: str) -> str:
    name = " ".join(re.findall(r"\w+", text.lower()))
    return _PLACE_ALIASES.get(name, name)


def _wanted_places(location: str, country: str) -> set[str]:
    parts = {_place(p) for p in location.split(",")} - {""}
    if country.lower() == "us":
        parts = {_US_STATES.get(p, p) for p in parts}
    return parts


def _posting_places(posting: Posting) -> set[str]:
    names = list(posting.location_area) + (posting.location or "").split(",")
    return {_place(n) for n in names} - {""}


def same_place(a: str, b: str) -> bool:
    return bool(_place(a)) and _place(a) == _place(b)


def mentions_place(text: str, location: str) -> bool:
    """True if every part of `location` was written in `text`, allowing city and
    country aliases and upper-case US state codes ("TX")."""
    spoken = " " + " ".join(re.findall(r"\w+", text.lower())) + " "
    parts = [p for p in location.split(",") if _place(p)]
    for part in parts:
        name = _place(part)
        spellings = {name, " ".join(re.findall(r"\w+", part.lower()))}
        spellings |= {alias for alias, full in _PLACE_ALIASES.items() if full == name}
        spellings |= {_US_STATES[name]} if name in _US_STATES else set()
        codes = [code.upper() for code, full in _US_STATES.items() if full == name]
        if not (any(f" {s} " in spoken for s in spellings)
                or any(re.search(rf"\b{code}\b", text) for code in codes)):
            return False
    return bool(parts)


_NOT_PLACES = {"a", "an", "the", "our", "office", "remote", "hybrid", "onsite", "person"}


def full_location(text: str, location: str, role: str) -> str:
    """Put back narrower parts the user wrote before `location` ("in Austin, Texas"
    must not become "Texas"). Only ever narrows the search."""
    spellings = [re.escape(location)]
    spellings += [code.upper() for code, full in _US_STATES.items() if full == _place(location)]
    segment = r"[^\W\d_][\w.'-]*(?: [^\W\d_][\w.'-]*){0,2}"
    match = re.search(
        rf"(?:^|\b(?:in|near|around|at)[ \t]+)((?:{segment},[ \t]*)+)(?:{'|'.join(spellings)})\b",
        text, re.IGNORECASE | re.MULTILINE,
    )
    if not match:
        return location
    parts = [p.strip() for p in match.group(1).split(",") if p.strip()]
    skip = _NOT_PLACES | _words(role)
    if any(_words(p) & skip for p in parts):
        return location
    return ", ".join([*parts, location])


def filter_relevant(
    postings: Iterable[Posting], role: RoleQuery, title_variants: Iterable[str] = ()
) -> tuple[list[Posting], int]:
    """Return (kept, number dropped). A title must contain every word of the role
    (or of a planned variant); every part of the location must be one of the
    posting's places."""
    if role.missing_essentials():
        raise ValueError(f"incomplete request: missing {role.missing_essentials()}")

    titles = [_role_words(t) for t in (role.role, *title_variants) if _role_words(t)]
    wanted = _wanted_places(role.location, role.country)
    postings = list(postings)
    kept = [
        p for p in postings
        if any(t <= _words(p.title) for t in titles) and wanted <= _posting_places(p)
    ]
    return kept, len(postings) - len(kept)
