"""View-model tests: what the UI shows must come from the report itself."""

import json
import pathlib

import pytest

from scout.state import RoleQuery
from scout.ui.format import currency, plural, present, skill_name
from scout.ui.progress import Progress, from_report
from scout.ui.report import (
    Report, clarifications, downloads, evidence_links, flags, heading, metrics, skill_bars,
    skill_coverage, slug, suggestions, tidy_answer,
)
from scout.ui.settings import load_settings
from scout.ui.theme import esc

SAMPLES = pathlib.Path(__file__).resolve().parents[1] / "samples"
FOLDERS = {"bangalore": "clear-data-analyst-bangalore", "texas": "ambiguous-engineer-texas"}


def sample(key):
    """A genuine recorded report, built the way the app builds a live one."""
    def read(name):
        return (SAMPLES / FOLDERS[key] / name).read_text(encoding="utf-8")

    request = {"bangalore": "We need to hire a Data Analyst in Bangalore",
               "texas": "Engineer, Texas"}[key]
    return Report(brief=json.loads(read("brief.json")),
                  evidence=json.loads(read("evidence.json")),
                  markdown=read("brief.md"), request=request, heading=request)


def values(report):
    return {m.label: m.value for m in metrics(report)}


@pytest.fixture(params=list(FOLDERS))
def recorded_report(request):
    return sample(request.param)


def test_metrics_are_read_from_the_recorded_evidence(recorded_report):
    analysis, shown = recorded_report.evidence["analysis"], values(recorded_report)
    salary = analysis["salary"]

    assert shown["Postings analysed"] == str(analysis["unique_postings_analysed"])
    assert shown["Median disclosed salary"] == currency(salary["currency"], salary["median"])
    assert shown["Hiring outlook"] == recorded_report.brief["hiring_outlook"]["label"]
    assert shown["Median posting age"] == f"{analysis['recency_days_median']:g} days"


def test_skill_bars_keep_the_reports_counts(recorded_report):
    analysis = recorded_report.evidence["analysis"]

    assert [(b.name, b.count) for b in skill_bars(recorded_report)] == [
        (skill_name(s["name"]), s["count"]) for s in analysis["skills"][:8]]


def test_downloads_hold_the_report_unchanged_except_presentation(recorded_report):
    prefix = slug(recorded_report.heading) + "-"
    named = {name: data for _, name, data, _ in downloads(recorded_report)}
    assert all(name.startswith(prefix) for name in named)
    files = {name[len(prefix):]: data for name, data in named.items()}

    assert json.loads(files["brief.json"]) == recorded_report.brief
    assert json.loads(files["evidence.json"]) == recorded_report.evidence
    markdown = files["brief.md"].decode()
    assert markdown.startswith("# Talent market brief") and "INR " not in markdown


def test_clarifications_are_read_from_the_run_notes():
    assert [answer for _, answer in clarifications(sample("texas"))] == [
        "Just engineer, any discipline", "All engineering disciplines, keep it as engineer"]
    assert clarifications(sample("bangalore")) == []


def report_without(**changes):
    report = sample("bangalore")
    analysis = report.evidence["analysis"]
    analysis.update(changes)
    return report


def test_missing_salary_is_said_not_invented():
    salary = {"currency": "INR", "median": None, "p25": None, "p75": None, "disclosed_count": 0,
              "disclosure_rate": 0.0, "concentrated": False}
    report = report_without(salary=salary)

    assert values(report)["Median disclosed salary"] == "Not available"
    assert any("salary" in f.title.lower() for f in flags(report))


def test_missing_and_partial_skills_are_flagged():
    none = report_without(skills=[], skill_evidence={})
    partial = report_without(skills_analysed=15)

    assert skill_bars(none) == []
    assert any("skills" in f.title.lower() for f in flags(partial))
    assert any("15 of" in f.detail for f in flags(partial))


def test_an_empty_report_does_not_crash():
    report = sample("bangalore")
    report.evidence.update(analysis=None, postings=[])
    report.brief["hiring_outlook"] = {"label": None, "confidence": "Low", "reason": "x", "basis": "y"}

    assert values(report)["Postings analysed"] == "0"
    assert values(report)["Hiring outlook"] == "Not available"
    assert skill_bars(report) == []


def test_evidence_links_are_http_only():
    report = sample("bangalore")
    first = report.evidence["postings"][0]
    report.evidence["postings"].insert(0, {**first, "id": "bad", "redirect_url": "javascript:x"})

    assert evidence_links(report, ["bad"]) == []
    assert evidence_links(report, [first["id"]])[0][1].startswith("https://")


def test_external_text_is_inert_in_html():
    out = esc("<img src=x> [a](javascript:x) **b** $5 `c`\n# h")

    assert "<" not in out and "\n" not in out
    for char in "[]*$`":
        assert char not in out


def test_salary_states_its_currency_and_period():
    pay = next(m for m in metrics(sample("bangalore")) if m.label == "Median disclosed salary")

    assert pay.value == "₹11,00,000" and pay.unit == "per year"


def test_file_names_come_from_the_request():
    assert slug("We need to hire a Data Analyst, in Bangalore!") == (
        "we-need-to-hire-a-data-analyst-in-bangalore")
    assert slug("../..\\ <>:") == "research" and len(slug("x " * 200)) <= 60


@pytest.mark.parametrize(
    "changes,status",
    [({"unique_postings_analysed": 0, "skills_analysed": 0, "skills": []}, "no_postings"),
     ({"skills_analysed": 0, "skills": []}, "failed"),
     ({"skills_analysed": 15}, "incomplete"),
     ({"skills_analysed": 39, "skills": []}, "none_found"),
     ({"skills_analysed": 39, "skills": [{"name": "sql", "count": 1}]}, "thin"),
     ({"skills_analysed": 39, "skills": [{"name": "sql", "count": 9}]}, "complete")],
)
def test_skill_coverage_tells_the_cases_apart(changes, status):
    coverage = skill_coverage(report_without(**changes))

    assert coverage.status == status and coverage.message


def test_skill_coverage_is_a_share_of_relevant_postings():
    coverage = skill_coverage(sample("texas"))

    assert (coverage.processed, coverage.total, coverage.percent) == (15, 44, 34)


@pytest.mark.parametrize(
    "question,expected",
    [("'Engineer' is broad. Which kind (for example software, civil or sales)?",
      "Software Engineer"),
     ("You mentioned Bangalore and Pune. Which single market should this search cover?",
      "Bangalore"),
     ("I could not turn 'since May' into a date range. Which posting date range?", "last 14 days"),
     ("Which job title should I search for?", None)],
)
def test_suggestions_follow_the_question(question, expected):
    offered = suggestions([question])

    assert (offered[0] if offered else None) == expected
    assert suggestions([question, "Which city?"]) == []


def states(progress):
    return dict(zip(("understand", "clarify", "search", "analyse", "brief"),
                    [s.state for s in progress.stages()]))


def test_progress_follows_the_nodes_that_run():
    progress = Progress()
    progress.start("intake")
    assert states(progress)["understand"] == "active"

    progress.start("clarify")
    progress.wait()
    assert states(progress)["clarify"] == "waiting" and states(progress)["search"] == "pending"

    for node in ("clarify", "revalidate", "plan_search", "fetch_postings", "broaden"):
        progress.start(node)
    assert states(progress)["search"] == "active" and "broadened once" in progress.stages()[2].note

    for node in ("analyse", "write_brief"):
        progress.start(node)
    progress.finish()
    assert set(states(progress).values()) == {"done"}


def test_a_clear_request_skips_clarification_and_a_stop_skips_research():
    clear, stopped = Progress(), Progress()
    for node in ("intake", "plan_search"):
        clear.start(node)
    for node in ("intake", "clarify", "stop_gracefully"):
        stopped.start(node)
    stopped.finish()

    assert states(clear)["clarify"] == "skipped"
    assert [states(stopped)[k] for k in ("search", "analyse", "brief")] == [
        "skipped", "skipped", "done"]


def test_a_finished_run_shows_only_the_stages_it_went_through():
    assert states(from_report(sample("bangalore")))["clarify"] == "skipped"
    assert states(from_report(sample("texas")))["clarify"] == "done"


KEYS = {"GROQ_API_KEY": "g", "ADZUNA_APP_ID": "i", "ADZUNA_APP_KEY": "k"}


@pytest.mark.parametrize("env,configured", [({}, False), ({**KEYS, "ADZUNA_APP_KEY": " "}, False),
                                            (KEYS, True)])
def test_research_needs_only_the_three_keys(env, configured):
    assert load_settings(env).configured is configured


@pytest.mark.parametrize(
    "amount,expected",
    [(850000, "₹8,50,000"), (1100000, "₹11,00,000"), (123456789, "₹12,34,56,789"),
     (999, "₹999"), (1000, "₹1,000")],
)
def test_rupees_use_indian_grouping(amount, expected):
    assert currency("INR", amount) == expected


def test_other_currencies_are_unchanged():
    assert currency("USD", 230000) == "USD 230,000"
    assert present("USD 111,500 to INR 1,450,000 per year") == "USD 111,500 to ₹14,50,000 per year"


@pytest.mark.parametrize(
    "before,after",
    [("1 postings", "1 posting"),
     ("1 unique postings matched", "1 unique posting matched"),
     ("Only 1 relevant postings (below", "Only 1 relevant posting (below"),
     ("1 postings outside the date range (older or undated) were excluded.",
      "1 posting outside the date range (older or undated) was excluded."),
     ("from 1 of 5 postings", "from 1 of 5 postings"),
     ("from 1 of 1 postings", "from 1 of 1 posting"),
     ("11 postings, 21 postings", "11 postings, 21 postings"),
     ("from 1 employers in total", "from 1 employer in total")],
)
def test_singular_and_plural(before, after):
    assert plural(before) == after


@pytest.mark.parametrize(
    "name,expected",
    [("sql", "SQL"), ("aws", "AWS"), ("python", "Python"), ("azure", "Azure"),
     ("databricks", "Databricks"), ("snowflake", "Snowflake"), ("dbt", "dbt"),
     ("power bi", "Power BI"), ("data analytics", "Data analytics"), ("ci/cd", "CI/CD")],
)
def test_skill_capitalisation(name, expected):
    assert skill_name(name) == expected


def one_salary():
    return report_without(salary={
        "currency": "INR", "median": 850000.0, "p25": None, "p75": None, "disclosed_count": 1,
        "disclosure_rate": 1 / 39, "concentrated": False})


def test_a_single_salary_is_not_presented_as_a_benchmark():
    report = one_salary()
    pay = next(m for m in metrics(report) if "salary" in m.label.lower())
    markdown = downloads(report)[0][2].decode()

    assert pay.value == "₹8,50,000" and "insufficient evidence" in pay.detail.lower()
    assert "median" not in pay.label.lower()
    assert any("reliable market salary benchmark" in f.detail for f in flags(report))
    assert "reliable market salary benchmark" in markdown


@pytest.mark.parametrize(
    "role,location,country,expected",
    [("data engineer", "Pune", "in", "Data Engineer — Pune, India"),
     ("QA engineer", "austin, Texas", "us", "QA Engineer — Austin, Texas, United States"),
     ("Data Analyst", "India", "in", "Data Analyst — India"),
     (None, None, None, "the request")],
)
def test_the_heading_is_the_resolved_role_and_location(role, location, country, expected):
    query = None if role is None else RoleQuery(role=role, location=location, country=country)

    assert heading(query, "the request") == expected


@pytest.mark.parametrize(
    "answer,sent",
    [("Bangalore please", "Bangalore"), ("Pune, please.", "Pune"), ("I meant Pune", "Pune"),
     ("Bangalore, thank you!", "Bangalore"), ("Software Engineer, backend please", "Software Engineer, backend"),
     ("last 14 days", "last 14 days"), ("please", "please"), ("Pleasanton", "Pleasanton")],
)
def test_conversational_filler_is_not_searched_as_a_place(answer, sent):
    assert tidy_answer(answer) == sent


def test_the_markdown_download_credits_the_adzuna_api():
    markdown = downloads(sample("bangalore"))[0][2].decode("utf-8")
    assert "[The Adzuna API](https://www.adzuna.co.uk/)" in markdown
