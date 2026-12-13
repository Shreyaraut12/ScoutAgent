"""Screens: the conversation and the research dashboard."""

from __future__ import annotations

import streamlit as st

from scout.ui import theme
from scout.ui.format import present, skill_name
from scout.ui.progress import from_report
from scout.ui.report import (
    NO_BENCHMARK, Report, clarifications, display, downloads, employer_bars, evidence_links,
    flags, metrics, retrieved_on, single_salary, skill_bars, skill_coverage,
)

# anchors must equal the ids Streamlit derives from the headings
SECTIONS = (("summary", "Summary"), ("insights", "Insights"),
            ("recommendations", "Recommendations"), ("hiring-outlook", "Hiring outlook"),
            ("run-notes", "Run notes"))


def conversation(transcript: list[tuple[str, str]]) -> None:
    for who, line in transcript:
        theme.bubble(who, line)


def _header(report: Report) -> None:
    theme.html(f'<span class="tag">Job data retrieved {theme.esc(retrieved_on(report))}</span>'
               f'<div class="title">{theme.esc(report.heading)}</div>')
    for column, (label, name, data, mime) in zip(st.columns([2, 2, 2, 4]), downloads(report)):
        column.download_button(label, data, file_name=name, mime=mime, key=f"download_{mime}_{label}",
                               icon=":material/download:", on_click="ignore", width="stretch")


def _skills(report: Report) -> str:
    cover = skill_coverage(report)
    meter = (f'<div class="meter"><span style="width:{cover.percent}%"></span></div>'
             f'<div class="muted">{present(f"Read {cover.processed} of {cover.total} postings")} '
             f'({cover.percent}% coverage)</div>') if cover.total else ""
    return theme.bar_card("Skills named in postings", skill_bars(report),
                          note=meter + f'<p class="muted">{theme.esc(cover.message)}</p>')


def _insights(report: Report) -> None:
    insights = report.brief.get("insights", [])
    if not insights:
        theme.html('<p class="muted">Not available.</p>')
    for insight in insights:
        count = present(f"{insight['n_postings']} postings")
        theme.html(f'<div class="item">{theme.esc(display(report, insight["text"]))}<br>'
                   f'{theme.pill(insight["confidence"])} <span class="muted">{count}</span></div>')
        links = evidence_links(report, insight.get("evidence_ids", []))
        if links:
            with st.expander(present(f"Evidence: {len(links)} of {insight['n_postings']} postings")):
                theme.html(f'<a class="adzuna-label" href="{theme.ADZUNA_URL}" target="_blank" '
                           'rel="noopener noreferrer">Adzuna</a><ul class=notes>' + "".join(
                    f'<li><a href="{theme.html_attr(url)}" target="_blank" rel="noopener noreferrer">'
                    f"{theme.esc(label)}</a></li>" for label, url in links) + "</ul>")


def dashboard(report: Report) -> None:
    brief = report.brief
    theme.workflow(from_report(report))
    _header(report)
    pairs = clarifications(report)
    asked = f" · {len(pairs)} clarification{'s' if len(pairs) > 1 else ''}" if pairs else ""
    with st.expander(f"Conversation{asked}"):
        conversation(report.history or [("you", report.request)])
    for flag in flags(report):
        theme.callout(flag.title, present(flag.detail))
    theme.html(theme.metric_cards(metrics(report)))
    theme.html('<div class="grid two">' + _skills(report)
               + theme.bar_card("Employers with most postings", employer_bars(report),
                                note="" if employer_bars(report) else
                                '<p class="muted">Not available.</p>')
               + "</div>")
    theme.html('<nav class="jump">' + "".join(
        f'<a href="#{key}" target="_self">{label}</a>' for key, label in SECTIONS) + "</nav>")

    theme.section("summary", "Summary")
    summary = display(report, brief["summary"])
    if single_salary(report):
        summary += f" {NO_BENCHMARK}: only one posting discloses pay."
    theme.html(f'<p class="lead">{theme.esc(summary)}</p>')

    theme.section("insights", "Insights")
    _insights(report)

    theme.section("recommendations", "Recommendations")
    advice = brief.get("recommendations") or {}
    if single_salary(report):
        band = f"{NO_BENCHMARK}."
    else:
        band = present(advice.get("salary_band") or "not available")
    skills = ", ".join(skill_name(s) for s in advice.get("top_skills") or [])
    theme.html("".join(
        f'<div class="item"><span class="muted">{label}</span><br>{theme.esc(value)}</div>'
        for label, value in [
            ("Job title", advice.get("job_title") or "not available"),
            ("Salary band", band),
            ("Skills named most often", skills or "not available")]))

    theme.section("hiring-outlook", "Hiring outlook")
    outlook = brief.get("hiring_outlook") or {}
    theme.html(f'<div class="item"><b>{theme.esc(outlook.get("label") or "Not available")}</b><br>'
               f'{theme.esc(present(outlook.get("reason", "")))}<br>'
               f'<span class="muted">{theme.esc(outlook.get("basis", ""))}</span><br>'
               f'{theme.pill(outlook.get("confidence") if outlook.get("label") else None)}</div>')

    theme.section("run-notes", "Run notes")
    theme.html('<p class="muted">How this was produced, its assumptions and limitations.</p>'
               "<ul class=notes>"
               + "".join(f"<li>{theme.esc(display(report, n))}</li>" for n in brief.get("run_notes", []))
               + "</ul>")
