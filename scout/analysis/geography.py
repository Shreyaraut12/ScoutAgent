"""
Read the geographic scope from the user's own words. The model only points at a
place; this module decides how much of it the user wrote, and whether they named
more than one market.

Rules (no gazetteer, so deliberately conservative):
  * narrower parts written before the place, joined by commas, are kept;
  * broader parts written after it are kept when they are known regions;
  * places joined by "or", "and", "/", "&" (or a list of known cities/states)
    are several markets: none is chosen.
"""

from __future__ import annotations

import re
from typing import Iterable, Optional

from scout.analysis.relevance import _PLACE_ALIASES, _US_STATES, _place, _words

_ALTERNATIVE = {"or", "and", "/", "&"}
_SPLIT = re.compile(
    r"(,|;|:|\?|!|\.(?!\w)|\n|/|&|\b(?:or|and|in|near|around|at|for|to|with|from|of|who|posted|"
    r"within|please)\b)", re.IGNORECASE,
)
_NEGATIONS = {"not", "outside", "except", "excluding"}
_NOT_PLACES = set(
    "a an the our office remote hybrid onsite person urgent urgently asap immediately full part "
    "time contract permanent senior junior experience years salary team surrounding area areas "
    "nearby also hire hiring need we looking role job jobs both either only fresher freshers last "
    "past days weeks months sql python excel engineer analyst developer manager".split()
)
_COUNTRIES = set(
    "australia austria belgium brazil canada switzerland germany spain france uk india italy "
    "mexico netherlands poland singapore us europe".split()
) | {"new zealand", "south africa"}
_INDIAN_STATES = {
    "andhra pradesh", "assam", "bihar", "chhattisgarh", "goa", "gujarat", "haryana",
    "himachal pradesh", "jharkhand", "karnataka", "kerala", "madhya pradesh", "maharashtra",
    "odisha", "punjab", "rajasthan", "tamil nadu", "telangana", "uttar pradesh", "uttarakhand",
    "west bengal",
}
_CITIES = set(
    "bangalore mumbai delhi pune hyderabad chennai kolkata ahmedabad gurgaon noida jaipur kochi "
    "indore chandigarh coimbatore austin dallas houston denver seattle boston chicago atlanta "
    "london manchester berlin toronto sydney".split()
) | {"new york", "san francisco", "los angeles", "san antonio"}


def _name(segment: str) -> str:
    """Comparable place name; an upper-case US state code becomes the state."""
    stripped = segment.strip(" .")
    if stripped.isupper() and stripped.lower() in _US_STATES:
        return _US_STATES[stripped.lower()]
    return _place(stripped)


def _kind(segment: str) -> Optional[str]:
    name = _name(segment)
    if name in _US_STATES.values() or name in _INDIAN_STATES:
        return "state"
    if name in _COUNTRIES:
        return "country"
    return "city" if name in _CITIES else None


def _place_like(segment: str, role_words: set[str]) -> bool:
    words = re.findall(r"[^\W\d_]+", segment)
    if not words or len(words) > 3 or any(c.isdigit() for c in segment):
        return False
    return not ({w.lower() for w in words} & _NOT_PLACES) and not (_words(segment) & role_words)


def _segments(text: str) -> tuple[list[str], list[set[str]]]:
    """Non-empty segments and, between each pair, the separators that joined them."""
    pieces = _SPLIT.split(text)
    segments: list[str] = []
    links: list[set[str]] = []
    pending: set[str] = set()
    for i, piece in enumerate(pieces):
        if i % 2:
            pending.add(piece.lower())
            continue
        if not piece.strip():
            continue
        if segments:
            links.append(pending)
        segments.append(piece.strip())
        pending = set()
    return segments, links


def _analyse(text: str, part: str, role_words: set[str]):
    """None if `part` is not in this text, else (location or None, alternatives)."""
    segments, links = _segments(text)
    target = _name(part)
    lowered = text == text.lower()

    anchor, exact = None, True
    for i, segment in enumerate(segments):
        if _name(segment) == target:
            anchor = i
            break
    if anchor is None:
        for i, segment in enumerate(segments):
            if re.search(rf"\b{re.escape(part.strip())}\b", segment, re.IGNORECASE):
                anchor, exact = i, False
                break
    if anchor is None:
        return None

    low = high = anchor
    # in normally-cased text a place starts with a capital ("fintech, Bangalore" is not one)
    while (exact and low and links[low - 1] == {","} and _place_like(segments[low - 1], role_words)
           and (lowered or segments[low - 1][0].isupper())):
        low -= 1
    while high + 1 < len(segments) and links[high] == {","} and _kind(segments[high + 1]):
        high += 1
    chain = segments[low:high + 1]
    if not exact:
        chain[0] = part.strip()

    if low and segments[low - 1].lower().split()[-1:][0] in _NEGATIONS:
        return None, []

    others = []
    for neighbour, link in ((low - 1, low - 1), (high + 1, high)):
        if 0 <= neighbour < len(segments) and links[link] & _ALTERNATIVE:
            candidate = segments[neighbour]
            proper = lowered or candidate[0].isupper()
            if _place_like(candidate, role_words) and (proper or _kind(candidate)):
                others.append(candidate)
    for kind in ("city", "state", "country"):
        names = {_name(s) for s in chain if _kind(s) == kind}
        if len(names) > 1:
            others = [s for s in chain if _kind(s) == kind]
            chain = others[:1]
    if others:
        return None, list(dict.fromkeys([", ".join(chain), *others]))

    spelled = [_name(s).title() if s.isupper() and s.lower() in _US_STATES else s for s in chain]
    return ", ".join(spelled), []


def resolve_location(
    texts: Iterable[str], location: str, role: str
) -> tuple[Optional[str], list[str]]:
    """`texts` newest first: the latest thing the user said about the place wins.
    Returns (location, []) or (None, the competing places)."""
    role_words = _words(role or "")
    parts = [p.strip() for p in re.split(r",|/|&|\bor\b|\band\b", location, flags=re.I) if p.strip()]
    joined = re.search(r"/|&|\bor\b|\band\b", location, re.IGNORECASE)
    for text in texts:
        if joined and all(re.search(rf"\b{re.escape(p)}\b", text, re.I) for p in parts):
            return None, parts
        for part in parts:
            found = _analyse(text, part, role_words)
            if found is not None:
                return found
    return location, []
