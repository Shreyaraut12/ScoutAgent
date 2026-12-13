"""
What the screen shows, derived only from a report (brief + evidence). No number
is computed here beyond formatting, and nothing is filled in when absent.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlsplit

from scout.analysis.geography import COUNTRY_CODES
from scout.cli import evidence_of
from scout.nodes.write import render_markdown
from scout.state import RoleQuery
from scout.ui.format import currency, present, skill_name

MODEL_DOWN = "The language model was unavailable"
NO_BENCHMARK = "Insufficient evidence for a reliable market salary benchmark"
COUNTRY_NAMES = {
    "au": "Australia", "at": "Austria", "be": "Belgium", "br": "Brazil", "ca": "Canada",
    "ch": "Switzerland", "de": "Germany", "es": "Spain", "fr": "France", "gb": "United Kingdom",
    "in": "India", "it": "Italy", "mx": "Mexico", "nl": "Netherlands", "nz": "New Zealand",
    "pl": "Poland", "sg": "Singapore", "us": "United States", "za": "South Africa",
}


@dataclass(frozen=True)
class Example:
    key: str
    title: str
    blurb: str
    request: str
    icon: str


EXAMPLES = [
    Example("analyst", "Data Analyst in Bangalore", "A clear request. Research starts straight away.",
            "We need to hire a Data Analyst in Bangalore", ":material/monitoring:"),
    Example("engineer", "Engineer in Texas", "An ambiguous request. The agent asks before it searches.",
            "We need to hire an Engineer in Texas", ":material/forum:"),
]


@dataclass
class Report:
    brief: dict
    evidence: dict
    markdown: str
    request: str        # as the user wrote it
    heading: str        # what was actually researched
    history: tuple = ()  # (who, line) as it appeared on screen


@dataclass(frozen=True)
class Metric:
    label: str
    value: str
    detail: str = ""
    confidence: Optional[str] = None
    unit: str = ""


@dataclass(frozen=True)
class Bar:
    name: str
    count: int
    total: int


@dataclass(frozen=True)
class Flag:
    title: str
    detail: str


@dataclass(frozen=True)
class Coverage:
    status: str     # no_postings | failed | incomplete | none_found | thin | complete
    processed: int
    total: int
    percent: int
    message: str


def _capitalise(text: str) -> str:
    """Capitalise lower-case words, keeping common acronyms and anything already cased."""
    words = []
    for word in text.split():
        if word in {"qa", "ux", "ui", "ai", "ml", "sql", "hr", "it", "bi"}:
            word = word.upper()
        elif word.islower() and word not in {"of", "and"}:
            word = word[:1].upper() + word[1:]
        words.append(word)
    return " ".join(words)


def heading(query: Optional[RoleQuery], request: str) -> str:
    """"Data Engineer — Pune, India", or the request if nothing was resolved."""
    if not query or not (query.role and query.location and query.country):
        return request
    place = _capitalise(query.location)
    last = query.location.split(",")[-1].strip(" .").lower()
    country = COUNTRY_NAMES.get(query.country)
    if country and COUNTRY_CODES.get(last) != query.country:
        place = f"{place}, {country}"
    return f"{_capitalise(query.role)} — {place}"


_ASKED = re.compile(r"^Asked: (.*) Answered: (.*)$")


def clarifications(report: Report) -> list[tuple[str, str]]:
    """(question, answer) pairs, as recorded in the run notes."""
    matches = (_ASKED.match(n) for n in report.brief.get("run_notes", []))
    return [(m.group(1), m.group(2)) for m in matches if m]


def live_report(state: dict, thread_id: str, request: str, history=()) -> Report:
    brief = state["brief"]
    query = None if state.get("unresolved") else state.get("parsed")
    return Report(
        brief=brief.model_dump(mode="json"), evidence=evidence_of(state, thread_id),
        markdown=render_markdown(brief, state.get("postings", [])), request=request,
        heading=heading(query, request), history=tuple(history),
    )


def _analysis(report: Report) -> dict:
    return report.evidence.get("analysis") or {}


def retrieved_on(report: Report) -> str:
    days = sorted({t[:10] for t in report.evidence.get("data_retrieved_at") or []})
    return " and ".join(days) if days else "not recorded"


def posting_dates(report: Report) -> str:
    days = sorted(p["created"][:10] for p in report.evidence.get("postings", []) if p.get("created"))
    return f"{days[0]} to {days[-1]}" if days else "not available"


def _salary_confidence(report: Report) -> Optional[str]:
    return next((i["confidence"] for i in report.brief.get("insights", [])
                 if i["text"].startswith("Median disclosed salary")), None)


def metrics(report: Report) -> list[Metric]:
    analysis = _analysis(report)
    total = analysis.get("unique_postings_analysed", 0)
    salary = analysis.get("salary") or {}
    outlook = report.brief.get("hiring_outlook") or {}
    code = salary.get("currency", "")
    period = f"per {salary.get('period') or 'year'}"

    if salary.get("median") is None:
        pay = Metric("Median disclosed salary", "Not available", "No employer-disclosed figures.")
    elif salary.get("disclosed_count") == 1:
        pay = Metric("Single disclosed salary", currency(code, salary["median"]),
                     f"Only 1 of {total} postings discloses pay. {NO_BENCHMARK}.",
                     _salary_confidence(report), unit=period)
    else:
        spread = ("" if salary.get("p25") is None else
                  f"Middle half {currency(code, salary['p25'])} to "
                  f"{currency(code, salary['p75'])}. ")
        pay = Metric("Median disclosed salary", currency(code, salary["median"]),
                     present(f"{spread}{salary['disclosed_count']} of {total} postings "
                             "disclose pay."),
                     _salary_confidence(report), unit=period)

    age = analysis.get("recency_days_median")
    return [
        Metric("Postings analysed", str(total), "Unique, relevant to role and location.",
               next((i["confidence"] for i in report.brief.get("insights", [])), None)),
        pay,
        Metric("Hiring outlook", outlook.get("label") or "Not available",
               "Demand side only. Candidate supply is unknown.",
               outlook.get("confidence") if outlook.get("label") else None),
        Metric("Median posting age", "Not available" if age is None else f"{age:g} days",
               f"Posted {posting_dates(report)}."),
    ]


def skill_bars(report: Report, limit: int = 8) -> list[Bar]:
    analysis = _analysis(report)
    read = analysis.get("skills_analysed", 0)
    return [Bar(skill_name(s["name"]), s["count"], read)
            for s in (analysis.get("skills") or [])[:limit]]


def skill_coverage(report: Report) -> Coverage:
    """How far the skill reading got, and what that allows the reader to conclude."""
    analysis = _analysis(report)
    total = analysis.get("unique_postings_analysed", 0)
    read = analysis.get("skills_analysed", 0)
    skills = analysis.get("skills") or []
    if not total:
        status, message = "no_postings", "Insufficient evidence: there are no postings to read."
    elif not read:
        status, message = "failed", (
            "Skill extraction did not run: the language model was unavailable, its output was "
            "unusable, or the call budget was used up.")
    elif read < total:
        status, message = "incomplete", (
            "Extraction is incomplete, so these counts cover only the postings that were read."
            if skills else
            "Extraction is incomplete and no skill was found in the postings that were read, so "
            "no reliable skill recommendation can be made.")
    elif not skills:
        status, message = "none_found", (
            "No skills identified: none of the short job descriptions named a concrete skill.")
    elif all(s["count"] < 2 for s in skills):
        status, message = "thin", (
            "Insufficient evidence for a recommendation: no skill appears in more than one posting.")
    else:
        status, message = "complete", "A mention in a posting does not mean the skill is required."
    percent = round(100 * read / total) if total else 0
    return Coverage(status, read, total, percent, message)


def employer_bars(report: Report) -> list[Bar]:
    analysis = _analysis(report)
    total = analysis.get("unique_postings_analysed", 0)
    return [Bar(e["name"], e["count"], total) for e in analysis.get("top_employers") or []]


PROVIDER_ERRORS = {
    "quota_exhausted": "Adzuna reports that the API quota is used up.",
    "total_budget": "This app has reached its lifetime limit of Adzuna calls.",
    "run_budget": "This run reached its limit of Adzuna calls, so the search stopped there.",
    "auth_failed": "Adzuna rejected the API keys.",
    "network_error": "Adzuna could not be reached (network problem or timeout).",
    "server_error": "Adzuna had a server error.",
    "cache_error": "The local quota ledger could not be used, so no call was made.",
    "missing_keys": "The Adzuna keys are missing.",
}


def flags(report: Report) -> list[Flag]:
    """What the reader must know before trusting the numbers."""
    analysis, found = _analysis(report), []
    total = analysis.get("unique_postings_analysed", 0)
    notes = report.brief.get("run_notes", [])

    if any(n.startswith(MODEL_DOWN) for n in notes):
        found.append(Flag("Language model unavailable",
                          "The request or the clarification could not be read by the model."))
    failures = []
    for note in notes:
        match = re.search(r"^Search .* failed: (\w+)\.$", note)
        if match:
            failures.append(PROVIDER_ERRORS.get(match.group(1), f"A search failed ({match.group(1)})."))
        elif "could not be saved" in note:
            failures.append(note)
    if failures:
        found.append(Flag("Job provider problem", " ".join(dict.fromkeys(failures))))
    if not total:
        found.append(Flag("No postings to analyse",
                          "Salary, skills and outlook are not available. See the run notes."))
        return found
    salary = analysis.get("salary") or {}
    if salary.get("median") is None:
        found.append(Flag("No disclosed salary", "No employer in these postings stated pay."))
    elif salary.get("disclosed_count") == 1:
        found.append(Flag("No reliable salary benchmark",
                          f"Only one posting discloses pay. {NO_BENCHMARK}."))
    elif salary.get("concentrated"):
        found.append(Flag(
            "Salary comes from few employers",
            f"{salary.get('top_employer')} supplies {salary.get('top_employer_count')} of "
            f"{salary.get('disclosed_count')} disclosed salaries."))
    read = analysis.get("skills_analysed", 0)
    if read < total:
        found.append(Flag("Skills are incomplete",
                          f"Skills were read from only {read} of {total} postings."))
    if any("older than" in n and "Cached data" in n for n in notes):
        found.append(Flag("Cached data is old", "Newer postings are missing from this report."))
    return found


def single_salary(report: Report) -> bool:
    return (_analysis(report).get("salary") or {}).get("disclosed_count") == 1


def display(report: Report, text: str) -> str:
    """A report sentence as shown: currency style, agreement and skill names."""
    if text.startswith("Most named skills:"):
        for skill in _analysis(report).get("skills") or []:
            text = re.sub(rf"(?<=[:,] ){re.escape(skill['name'])}(?= \()",
                          lambda m: skill_name(skill["name"]), text)
    return present(text)


def markdown_brief(report: Report) -> str:
    lines = []
    for line in report.markdown.split("\n"):
        if line.startswith("- Top skills: "):
            names = [s["name"] for s in _analysis(report).get("skills") or []]
            for name in names:
                line = re.sub(rf"(?<=[:,] ){re.escape(name)}(?=,|$)",
                              lambda m: skill_name(name), line)
        lines.append(display(report, line))
        if single_salary(report) and line.startswith("- Salary band: "):
            lines.append(f"- Salary benchmark: {NO_BENCHMARK} (only one posting discloses pay).")
    lines += ["", "Salary and vacancy data: [The Adzuna API](https://www.adzuna.co.uk/)."]
    return "\n".join(lines)


def postings_by_id(report: Report) -> dict:
    return {p["id"]: p for p in report.evidence.get("postings", [])}


def evidence_links(report: Report, ids: list[str], limit: int = 5) -> list[tuple[str, str]]:
    """(label, url) for supporting postings that have a safe web link."""
    known, links = postings_by_id(report), []
    for posting_id in ids:
        posting = known.get(posting_id)
        if not posting:
            continue
        url = posting.get("redirect_url") or ""
        try:
            parts = urlsplit(url)
        except ValueError:
            continue
        if parts.scheme in ("http", "https") and parts.netloc:
            company = posting.get("company") or "Employer not stated"
            links.append((f"{posting.get('title')} · {company}", url))
        if len(links) == limit:
            break
    return links


def slug(request: str) -> str:
    """A safe file-name stem made from the request."""
    words = "-".join(re.findall(r"[a-z0-9]+", request.lower()))
    return words[:60].strip("-") or "research"


_FILLER = re.compile(
    r"^(?:i meant|i mean)\s+|[\s,]*\b(?:please|thanks|thank you)\b[\s.!]*$", re.I)


def tidy_answer(answer: str) -> str:
    """A clarification answer without politeness, which the location reader would
    otherwise take as part of a place name."""
    return _FILLER.sub("", answer).strip() or answer


def suggestions(questions: list[str]) -> list[str]:
    """Example replies for a single question. They only fill the composer; any
    answer can be typed."""
    if len(questions) != 1:
        return []
    question = questions[0]
    broad = re.match(r"'(\w+)' is broad", question)
    if broad:
        kinds = {"engineer": ["Software", "Civil", "Mechanical"],
                 "analyst": ["Data", "Business", "Financial"],
                 "developer": ["Backend", "Frontend", "Mobile"],
                 "manager": ["Product", "Sales", "Operations"]}
        word = broad.group(1)
        return [f"{kind} {word.title()}" for kind in kinds.get(word.lower(), [])]
    several = re.match(r"You mentioned (.+?)\. Which single market", question)
    if several:
        return several.group(1).split(" and ")
    if "date range" in question:
        return ["last 14 days", "last 90 days", "default"]
    if question.startswith("Which country"):
        return ["India", "United Kingdom", "United States"]
    return []


def downloads(report: Report) -> list[tuple[str, str, bytes, str]]:
    """(button label, file name, content, MIME type)."""
    def as_json(data: dict) -> bytes:
        return json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")

    stem = slug(report.heading)
    return [
        ("Brief (.md)", f"{stem}-brief.md", markdown_brief(report).encode("utf-8"), "text/markdown"),
        ("Brief (.json)", f"{stem}-brief.json", as_json(report.brief), "application/json"),
        ("Evidence (.json)", f"{stem}-evidence.json", as_json(report.evidence),
         "application/json"),
    ]
