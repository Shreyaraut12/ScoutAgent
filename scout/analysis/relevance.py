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


_ABBREVIATIONS = {
    "ml": "machine learning", "bi": "business intelligence", "qa": "quality assurance",
    "ai": "artificial intelligence", "front end": "frontend", "back end": "backend",
}
_SAME_HEAD = [{"engineer", "developer", "programmer"}]
# What may follow the role inside one part of a title without changing the job.
_TRAILERS = set("i ii iii iv v 1 2 3 4 lead intern trainee level grade for with in at and remote "
                "hybrid contract".split())
# A dash is read two ways: inside a word ("E-commerce") or between parts ("Analyst-IDI").
_TITLE_SPLITS = tuple(
    re.compile(rf"{dash}|[,|():;\[\]]|\s/\s") for dash in (r"\s[-–—]\s*|\s*[-–—]\s", r"[-–—]"))
_LEVEL = re.compile(r"l?\d+|jobid")


def title_tokens(text: str) -> list[str]:
    """Ordered words of a job title: abbreviations expanded, plurals folded,
    seniority removed."""
    joined = " ".join(re.findall(r"[a-z0-9+#]+", text.lower().replace("&", " and ")))
    for short, full in _ABBREVIATIONS.items():
        joined = re.sub(rf"\b{short}\b", full, joined)
    words = [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
             for w in joined.split()]
    return [w for w in words if w not in _SENIORITY] or words


def title_matches(role: str, title: str) -> bool:
    """The role must appear as a phrase ("data analyst"), or inverted across two
    parts ("Analyst - Data"). The same words scattered in another job do not count."""
    wanted = title_tokens(role)
    if not wanted:
        return False
    title = re.sub(r"\b(front|back)[-–](end)\b", r"\1\2", title, flags=re.IGNORECASE)
    size = len(wanted)
    for split in _TITLE_SPLITS:
        parts = [t for t in (title_tokens(p) for p in split.split(title)) if t]
        for part in parts:
            for i in range(len(part) - size + 1):
                end = i + size
                if part[i:end] == wanted and (
                        end == len(part) or part[end] in _TRAILERS or _LEVEL.fullmatch(part[end])):
                    return True
        if size > 1 and any(
                a == [wanted[-1]] and b == wanted[:-1] for a, b in zip(parts, parts[1:])):
            return True
    return False


def _same_stem(a: str, b: str) -> bool:
    shared = 0
    while shared < min(len(a), len(b)) and a[shared] == b[shared]:
        shared += 1
    return a == b or shared >= max(4, min(len(a), len(b)) - 2)


def role_is_supported(role: str, text: str) -> bool:
    """Every word of the proposed role must come from what the user wrote."""
    wanted, typed = title_tokens(role), title_tokens(text)
    if not wanted:
        return False
    for position, word in enumerate(wanted):
        options = {word}
        if position == len(wanted) - 1 and len(wanted) > 1:  # same kind of job
            options |= next((group for group in _SAME_HEAD if word in group), set())
        if not any(_same_stem(option, t) for option in options for t in typed):
            return False
    return True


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


def filter_relevant(
    postings: Iterable[Posting], role: RoleQuery, title_variants: Iterable[str] = ()
) -> tuple[list[Posting], int]:
    """Return (kept, number dropped). A title must name the role (or a planned
    variant) as a phrase; every part of the location must be one of the posting's
    places."""
    if role.missing_essentials():
        raise ValueError(f"incomplete request: missing {role.missing_essentials()}")

    titles = [role.role, *title_variants]
    wanted = _wanted_places(role.location, role.country)
    postings = list(postings)
    kept = [
        p for p in postings
        if any(title_matches(t, p.title) for t in titles) and wanted <= _posting_places(p)
    ]
    return kept, len(postings) - len(kept)
