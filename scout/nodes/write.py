"""Assemble the five-section brief. The LLM only words the summary, and only if
every number it uses is one Python computed."""

from __future__ import annotations

import re
from typing import Iterable

from pydantic import BaseModel

from scout.analysis.confidence import confidence
from scout.analysis.outlook import outlook
from scout.nodes.analyse import money
from scout.nodes.deps import Deps
from scout.state import Analysis, HiringOutlook, MarketBrief, Posting, Recommendation, ScoutState


class BriefSummary(BaseModel):
    """A short plain-English summary of the supplied facts."""
    summary: str


SYSTEM = (
    "Write a 2-3 sentence hiring-market summary using only the facts given. Copy numbers exactly; "
    "add no number, unit conversion or claim about candidate supply."
)
# Units and vague quantities are claims the number check cannot verify.
_SCALE_WORDS = re.compile(
    r"\b(lakhs?|crores?|hundreds?|thousands?|millions?|billions?|dozens?|majority|twice|"
    r"doubl\w+|tripl\w+)\b|\d\s?[km]\b", re.I)


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def _faithful(summary: str, facts: str) -> bool:
    return (bool(summary.strip()) and not _SCALE_WORDS.search(summary)
            and _numbers(summary) <= _numbers(facts))


def _recommendation(state: ScoutState, analysis: Analysis, deps: Deps) -> Recommendation:
    query, salary = state["parsed"], analysis.salary
    title = " ".join(filter(None, [query.seniority, query.role])).strip()
    band = None
    if salary and salary.p25 is not None:
        band = (f"{money(salary, salary.p25)} to {money(salary, salary.p75)} per year (disclosed "
                f"salaries, n={salary.disclosed_count}, "
                f"{confidence(salary.disclosed_count, deps.config).value} confidence)")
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


def write_brief(state: ScoutState, deps: Deps) -> dict:
    analysis, query = state["analysis"], state["parsed"]
    view = outlook(analysis, deps.config)
    used = state.get("llm_calls_made", 0)
    label = view.label.value if view.label else "not available"

    if not analysis.unique_postings_analysed:
        summary = (f"No relevant postings were available for '{query.role}' in {query.location}, "
                   "so salary, skills and hiring outlook are not available.")
    else:
        facts = "\n".join([f"Role: {query.role}. Location: {query.location}.",
                           *(i.text for i in analysis.insights),
                           f"Hiring outlook (demand only): {label}."])
        written, used = deps.structured(BriefSummary, [("system", SYSTEM), ("human", facts)], used)
        if written and _faithful(written.summary, facts):
            summary = written.summary
        else:
            pay = next((i.text for i in analysis.insights if i.text.startswith("Median disclosed")),
                       "Salary is not available.")
            summary = (f"{analysis.unique_postings_analysed} unique postings matched '{query.role}' "
                       f"in {query.location}. {pay} Demand-side hiring outlook: {label}.")

    notes = state.get("run_notes", []) + _closing_notes(analysis)
    brief = MarketBrief(
        summary=summary, insights=analysis.insights,
        recommendations=_recommendation(state, analysis, deps),
        hiring_outlook=view, run_notes=notes,
    )
    return {"brief": brief, "llm_calls_made": used, "run_notes": notes}


def stop_gracefully(state: ScoutState, deps: Deps) -> dict:
    query = state["parsed"]
    missing = ", ".join(query.missing_essentials())
    notes = state.get("run_notes", []) + ["No search was run."]
    brief = MarketBrief(
        summary=f"Insufficient information to search: still missing {missing}. Nothing was assumed.",
        insights=[],
        recommendations=Recommendation(job_title=query.role or "not available"),
        hiring_outlook=HiringOutlook(
            label=None, reason="Hiring outlook not available: no search was run."),
        run_notes=notes,
    )
    return {"brief": brief, "run_notes": notes}


def render_markdown(brief: MarketBrief, postings: Iterable[Posting] = ()) -> str:
    """The five sections, with up to three source links per insight."""
    urls = {p.id: p.redirect_url for p in postings if p.redirect_url}
    lines = ["# Talent market brief", "", "## Summary", brief.summary, "", "## Insights"]
    for i in brief.insights:
        sources = [urls[e] for e in i.evidence_ids if e in urls][:3]
        links = " ".join(f"[{n}]({url})" for n, url in enumerate(sources, 1))
        lines.append(
            f"- {i.text} _({i.confidence.value} confidence, n={i.n_postings})_ {links}".rstrip())
    if not brief.insights:
        lines.append("- Not available.")
    rec, view = brief.recommendations, brief.hiring_outlook
    lines += [
        "", "## Recommendations",
        f"- Job title: {rec.job_title}",
        f"- Salary band: {rec.salary_band or 'not available'}",
        f"- Top skills: {', '.join(rec.top_skills) or 'not available'}",
        "", "## Hiring outlook",
        f"**{view.label.value if view.label else 'Not available'}** "
        f"({view.confidence.value} confidence). {view.reason}", "", f"_{view.basis}_",
        "", "## Run notes", *(f"- {n}" for n in brief.run_notes),
    ]
    return "\n".join(lines) + "\n"
