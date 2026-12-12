"""Assemble the five-section brief. The LLM only words the summary, and only if
every number it uses is one Python computed."""

from __future__ import annotations

import re
from typing import Iterable
from urllib.parse import quote, urlsplit

from pydantic import BaseModel

from scout.analysis.confidence import salary_confidence
from scout.analysis.outlook import outlook
from scout.nodes.analyse import money
from scout.nodes.deps import Deps
from scout.state import Analysis, HiringOutlook, MarketBrief, Posting, Recommendation, ScoutState


class Interpretation(BaseModel):
    """A qualitative reading of the findings, with no quantities."""
    interpretation: str


SYSTEM = (
    "In one or two sentences, describe in words what kind of candidate employers appear to want, "
    "based only on the listed skills. Do not use numbers, amounts, rankings, comparisons, pay, "
    "trends or anything about candidate availability."
)
# Python writes every quantitative statement. Anything that reads like a quantity,
# a ranking, a trend or a supply claim is refused from the model.
_NOT_QUALITATIVE = re.compile(
    r"\d|%|\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|"
    r"fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|"
    r"ninety|hundred|thousand|million|billion|lakh|crore|dozen|half|third|quarter|percent|majority|"
    r"minority|most|many|few|several|numerous|twice|double[ds]?|triple[ds]?|first|second|"
    r"more|less|fewer|than|highest|lowest|largest|biggest|leading|leads?|top|fastest|grow\w*|"
    r"ris\w+|declin\w+|increas\w+|decreas\w+|shortage|scarc\w+|abundant|plentiful|supply|"
    r"salar\w+|pay|paid)s?\b", re.I)


# A skill named in only a few postings says nothing about "what employers want".
MIN_SKILL_SHARE, MIN_COMMON_SKILLS = 0.10, 2


def interpretation_is_qualitative(text: str) -> bool:
    return bool(text.strip()) and not _NOT_QUALITATIVE.search(text)


def _recommendation(state: ScoutState, analysis: Analysis, deps: Deps) -> Recommendation:
    query, salary = state["parsed"], analysis.salary
    title = " ".join(filter(None, [query.seniority, query.role])).strip()
    band = None
    if salary and salary.p25 is not None:
        levels = ", all seniority levels" if query.seniority else ""
        band = (f"{money(salary, salary.p25)} to {money(salary, salary.p75)} per year (disclosed "
                f"salaries, n={salary.disclosed_count}{levels}, "
                f"{salary_confidence(salary, deps.config).value} confidence)")
    return Recommendation(job_title=title, salary_band=band,
                          top_skills=[s.name for s in analysis.skills if s.count > 1][:5])


def _closing_notes(analysis: Analysis) -> list[str]:
    notes = ["Match counts are search results per query, not market size."]
    salary = analysis.salary
    if salary and (salary.disclosed_count or salary.predicted_excluded):
        notes.append(
            "Salary uses employer-disclosed figures only, assumed annual; "
            f"{salary.predicted_excluded} predicted or unknown-source excluded, "
            f"{salary.single_bound_count} used from a single stated bound."
        )
    elif analysis.unique_postings_analysed:
        notes.append("Salary not available: no employer-disclosed figures.")
    if analysis.skills:
        notes.append("Skill counts are lower bounds: job descriptions are truncated snippets.")
    if (analysis.recency_days_median or 0) > 90:
        notes.append(f"Median posting age is {analysis.recency_days_median:g} days; "
                     "many listings may be stale.")
    return notes


SUPPLY_UNKNOWN = "Candidate supply is unknown (not measured)."


def _summary(state: ScoutState, analysis: Analysis, label: str) -> str:
    query, days = state["parsed"], state.get("date_window")
    recent = f", posted within the last {days} days" if days else ""
    pay = next((i.text for i in analysis.insights if i.text.startswith("Median disclosed")),
               "Salary is not available.")
    total, read = analysis.unique_postings_analysed, analysis.skills_analysed
    gap = "" if read >= total else f" Skills were analysed for only {read} of {total} postings."
    return (f"{total} unique postings matched '{query.role}' in {query.location}{recent}. {pay} "
            f"Demand-side hiring outlook: {label}. {SUPPLY_UNKNOWN}{gap}")


def write_brief(state: ScoutState, deps: Deps) -> dict:
    analysis, query = state["analysis"], state["parsed"]
    view = outlook(analysis, deps.config)
    used = state.get("llm_calls_made", 0)
    label = view.label.value if view.label else "not available"
    notes = list(state.get("run_notes", []))

    if not analysis.unique_postings_analysed:
        summary = (f"No relevant postings were available for '{query.role}' in {query.location}, "
                   f"so salary, skills and hiring outlook are not available. {SUPPLY_UNKNOWN}")
    else:
        summary = _summary(state, analysis, label)
        needed = max(2, MIN_SKILL_SHARE * analysis.unique_postings_analysed)
        skills = [s.name for s in analysis.skills[:8]
                  if s.count >= needed and not any(c.isdigit() for c in s.name)]
        if len(skills) < MIN_COMMON_SKILLS:
            notes.append("No model interpretation was added: the named skills are too scattered "
                         "to generalise from.")
        else:
            prompt = (f"Role: {query.role}\nSkills named in postings: {', '.join(skills)}")
            prompt = re.sub(r"\d+", "", prompt)
            written, used = deps.structured(
                Interpretation, [("system", SYSTEM), ("human", prompt)], used)
            if written and interpretation_is_qualitative(written.interpretation):
                summary += f" Model interpretation (not verified): {written.interpretation.strip()}"
            else:
                notes.append("No model interpretation was added (unavailable, or it contained "
                             "claims that cannot be checked).")

    notes += _closing_notes(analysis)
    brief = MarketBrief(
        summary=summary, insights=analysis.insights,
        recommendations=_recommendation(state, analysis, deps),
        hiring_outlook=view, run_notes=notes,
    )
    return {"brief": brief, "llm_calls_made": used, "run_notes": notes}


def stop_gracefully(state: ScoutState, deps: Deps) -> dict:
    query = state["parsed"]
    missing = ", ".join(query.missing_essentials())
    asked = " ".join(state.get("questions", []))
    notes = state.get("run_notes", []) + ["No search was run."]
    if state.get("llm_calls_made", 0) >= deps.config.max_llm_calls:
        why = (f"the language-model call budget of {deps.config.max_llm_calls} was used up before "
               "the request was understood")
    else:
        why = "the request could not be settled"
    if missing:
        why += f" (still missing {missing})"
    if asked:
        why += f". Open question: {asked}"
    brief = MarketBrief(
        summary=f"Insufficient information to search: {why}. Nothing was assumed. {SUPPLY_UNKNOWN}",
        insights=[],
        recommendations=Recommendation(job_title=query.role or "not available"),
        hiring_outlook=HiringOutlook(
            label=None, reason="Hiring outlook not available: no search was run."),
        run_notes=notes,
    )
    return {"brief": brief, "run_notes": notes}


def _md(text: str) -> str:
    """One line of text that cannot add links, HTML, headings or emphasis."""
    line = " ".join("".join(c if c.isprintable() else " " for c in str(text)).split())
    line = re.sub(r"([\\`*_\[\]|])", r"\\\1", line)
    return line.replace("<", "&lt;").replace(">", "&gt;")


def _link(url: str | None) -> str | None:
    """An http(s) URL safe inside a Markdown link, else None."""
    try:
        parts = urlsplit(url or "")
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    return quote(url, safe=":/?&=%#@+,;-._~!$'*")


def render_markdown(brief: MarketBrief, postings: Iterable[Posting] = ()) -> str:
    """The five sections, with up to three source links per insight."""
    urls = {p.id: _link(p.redirect_url) for p in postings}
    lines = ["# Talent market brief", "", "## Summary", _md(brief.summary), "", "## Insights"]
    for i in brief.insights:
        sources = [urls[e] for e in i.evidence_ids if urls.get(e)][:3]
        links = " ".join(f"[{n}]({url})" for n, url in enumerate(sources, 1))
        lines.append(
            f"- {_md(i.text)} _({i.confidence.value} confidence, n={i.n_postings})_ {links}".rstrip())
    if not brief.insights:
        lines.append("- Not available.")
    rec, view = brief.recommendations, brief.hiring_outlook
    lines += [
        "", "## Recommendations",
        f"- Job title: {_md(rec.job_title)}",
        f"- Salary band: {_md(rec.salary_band or 'not available')}",
        f"- Top skills: {_md(', '.join(rec.top_skills) or 'not available')}",
        "", "## Hiring outlook",
        f"**{view.label.value if view.label else 'Not available'}** "
        f"({view.confidence.value} confidence). {_md(view.reason)}", "", f"_{_md(view.basis)}_",
        "", "## Run notes", *(f"- {_md(n)}" for n in brief.run_notes),
    ]
    return "\n".join(lines) + "\n"
