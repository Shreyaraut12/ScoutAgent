"""Regression tests for the independent review's findings (ids in the section names)."""

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest

from scout.analysis.dates import requested_range, split_by_age
from scout.analysis.relevance import filter_relevant
from scout.analysis.salary import salary_stats
from scout.config import Config
from scout.graph import pending_questions, resume, start
from scout.nodes.intake import ParsedRequest, accept
from scout.nodes.plan import same_role
from scout.nodes.write import render_markdown
from scout.state import Outlook, Posting, RoleQuery
from scout.tools.adzuna import AdzunaClient
from test_adzuna import FIXTURE, QUERY, FakeHTTP, FakeResponse
from test_cli import Run
from test_graph import CLEAR, CLEAR_TEXT, NOW, FakeAdzuna, FakeLLM, raw, rows


def graph_for(tmp_path, llm, http, **config):
    return Run(tmp_path, llm, http, **config).make_graph()


def notes(state):
    return " | ".join(state["brief"].run_notes)


def posting(title="Data Analyst", pid="1", **extra):
    return Posting(id=pid, title=title, location="Bangalore",
                   location_area=["India", "Karnataka", "Bangalore"], **extra)


# ── M1: occupational relevance ───────────────────────────────────────────────
def kept(role, title, variants=()):
    query = RoleQuery(role=role, location="Bangalore", country="in")
    return len(filter_relevant([posting(title)], query, variants)[0]) == 1


@pytest.mark.parametrize(
    "title",
    ["Analyst - Data Engineer", "Data Science Analyst", "Data Management Analyst",
     "Senior Data Governance Analyst", "Data Analyst Manager", "Analyst, Data Engineering",
     "Engineer - Data Analyst Tools"],
)
def test_same_words_in_another_occupation_are_not_relevant(title):
    assert not kept("Data Analyst", title)


@pytest.mark.parametrize(
    "title",
    ["Data Analyst", "Senior Data Analyst", "Data Analysts - Finance", "Analyst - Data",
     "Analyst, Data", "Marketing Data Analyst (Remote)", "Data Analyst II",
     "DATA ANALYST L3", "Data Analyst- Finance", "Data Analyst -Technical Lead",
     "Data Analyst-IDI-CSR COE", "Business Analyst Data Analyst JobID JC0015828"],
)
def test_real_forms_of_the_role_are_relevant(title):
    assert kept("Data Analyst", title)


@pytest.mark.parametrize(
    "role,title",
    [("Engineer", "Software Engineer"), ("Frontend Developer", "Front-End Developer"),
     ("ML Engineer", "Machine Learning Engineer"),
     ("Sales and Marketing Manager", "Sales & Marketing Manager")],
)
def test_spelling_variants_of_a_title_still_match(role, title):
    assert kept(role, title)


@pytest.mark.parametrize("variant", ["Data Science Analyst", "Data Governance Analyst",
                                     "Data Engineering Analyst"])
def test_a_title_variant_may_not_add_a_different_specialism(variant):
    assert not same_role("Data Analyst", variant)


# ── M3: the model may not invent a role ──────────────────────────────────────
def role_accepted(request, proposed):
    parsed = ParsedRequest(role=proposed, location="Bangalore", country="in")
    return accept(parsed, [f"{request} in Bangalore"])[0].role


@pytest.mark.parametrize(
    "request_text,proposed",
    [("Data Analyst", "Data Engineer"), ("Software Engineer", "Software Architect"),
     ("Business Analyst", "Business Development Manager"), ("Data Analyst", "Business Analyst"),
     ("Product Manager", "Project Manager")],
)
def test_a_role_that_differs_from_the_users_is_refused(request_text, proposed):
    assert role_accepted(request_text, proposed) is None


@pytest.mark.parametrize(
    "request_text,proposed",
    [("Data Analyst", "Data Analyst"), ("ML engineers", "Machine Learning Engineer"),
     ("a software developer", "Software Engineer"), ("Senior Data Analysts", "Data Analyst"),
     ("someone to do data analysis", "Data Analyst"), ("Front-end developer", "Frontend Developer")],
)
def test_the_users_own_role_in_another_form_is_accepted(request_text, proposed):
    assert role_accepted(request_text, proposed) == proposed


# ── M2 / m2: location and country must agree ─────────────────────────────────
def country_after(request, location, model_country):
    parsed = ParsedRequest(role="Data Analyst", location=location, country=model_country)
    query, questions = accept(parsed, [request])
    return query.country, " ".join(questions)


@pytest.mark.parametrize("wrong", ["us", "gb", "United States"])
def test_a_country_that_contradicts_the_city_is_not_used(wrong):
    country, question = country_after("Data Analyst in Bangalore", "Bangalore", wrong)

    assert country is None and "country" in question


@pytest.mark.parametrize(
    "request_text,location,model,expected",
    [("Data Analyst in Bangalore", "Bangalore", "in", "in"),
     ("Data Analyst, Austin, Texas", "Texas", "us", "us"),
     ("Data Analyst in Mysuru, India", "Mysuru", "us", None),  # the user named India
     ("Data Analyst in London", "London", "gb", "gb")],
)
def test_country_follows_the_location_the_user_wrote(request_text, location, model, expected):
    country, _ = country_after(request_text, location, model)

    assert country == (expected or "in")


def test_an_unverifiable_place_asks_for_the_country():
    country, question = country_after("Data Analyst in Springfield", "Springfield", "us")

    assert country is None and "Springfield" in question


def test_the_users_country_answer_settles_it(tmp_path):
    llm = FakeLLM([{"role": "Data Analyst", "location": "Springfield", "country": "gb"}])
    graph = graph_for(tmp_path, llm, FakeAdzuna({}))
    assert pending_questions(start(graph, "Data Analyst in Springfield", "c"))

    state = resume(graph, "US", "c")

    assert state["parsed"].country == "us"


def test_a_corrected_location_does_not_keep_the_old_country(tmp_path):
    llm = FakeLLM([{"role": None, "location": "Bangalore", "country": "in"},
                   {"role": "Data Analyst", "location": "Austin"}])
    graph = graph_for(tmp_path, llm, FakeAdzuna({}))
    start(graph, "Someone in Bangalore", "c2")

    state = resume(graph, "Data Analyst, and make it Austin instead", "c2")

    assert state["parsed"].location == "Austin"
    assert state["parsed"].country != "in"


# ── M4: exact, timezone-aware date filtering ─────────────────────────────────
@pytest.mark.parametrize(
    "created,inside",
    [(NOW - timedelta(days=30), True),
     (NOW - timedelta(days=30, seconds=1), False),
     (NOW - timedelta(days=30, hours=23), False),
     (NOW + timedelta(seconds=1), False),
     (NOW + timedelta(days=5), False),
     (NOW.astimezone(timezone(timedelta(hours=5, minutes=30))) - timedelta(days=29), True)],
)
def test_date_window_boundaries(created, inside):
    kept_, _ = split_by_age([posting(created=created.isoformat())], 30, NOW)

    assert bool(kept_) is inside


def test_a_date_without_a_timezone_is_not_trusted():
    assert split_by_age([posting(created="2026-12-10T00:00:00")], 30, NOW)[0] == []


# ── M5: unsupported date wording and later corrections ───────────────────────
@pytest.mark.parametrize(
    "text,days",
    [("last two weeks", 14), ("Past 7 days", 7), ("within a week", 7), ("last 24 hours", 1),
     ("in the last three months", 90), ("Data Analyst in Bangalore", None),
     ("5 years experience", None), ("last 30 days, actually last 7 days", 7)],
)
def test_understood_date_wording(text, days):
    assert requested_range([text]) == (days, None)


@pytest.mark.parametrize(
    "text",
    ["since December 1", "posted this month", "only recent postings", "posted today",
     "past few days", "last 36 hours", "jobs posted after 1 December", "from the last quarter"],
)
def test_unsupported_date_wording_is_reported(text):
    days, unclear = requested_range([text])

    assert days is None and unclear


def test_the_latest_statement_wins():
    assert requested_range(["make it 7 days: last 7 days", "last 30 days"]) == (7, None)
    assert requested_range(["last 14 days", "since December"]) == (14, None)
    assert requested_range(["default", "since December"]) == (None, None)


def test_unclear_dates_are_asked_about_and_the_answer_is_used(tmp_path):
    http = FakeAdzuna({("data analyst", 1): rows(3)})
    graph = graph_for(tmp_path, FakeLLM([CLEAR]), http)
    paused = start(graph, f"{CLEAR_TEXT}, posted since December 1", "d")
    assert "date range" in " ".join(pending_questions(paused)) and http.calls == []

    state = resume(graph, "last 14 days", "d")

    assert state["search_plan"].max_days_old == 14
    assert {c["max_days_old"] for c in http.calls} == {14}


def test_an_unresolved_date_never_becomes_the_default(tmp_path):
    http = FakeAdzuna({})
    graph = graph_for(tmp_path, FakeLLM([CLEAR]), http)
    state = start(graph, f"{CLEAR_TEXT}, posted since December 1", "d2")
    for _ in range(3):
        if pending_questions(state):
            state = resume(graph, "since then", "d2")

    assert http.calls == []
    assert "date range" in state["brief"].summary


def test_a_date_corrected_during_clarification_replaces_the_first(tmp_path):
    llm = FakeLLM([{"location": "Bangalore", "country": "in"}, CLEAR])
    http = FakeAdzuna({("data analyst", 1): rows(3)})
    graph = graph_for(tmp_path, llm, http)
    start(graph, "Someone in Bangalore, last 30 days", "d3")

    state = resume(graph, "Data Analyst, last 7 days", "d3")

    assert state["search_plan"].max_days_old == 7


# ── M6: the outlook keeps the original demand baseline ───────────────────────
class Widening(FakeAdzuna):
    def __call__(self, url, params=None, timeout=None):
        self.count = {30: 60, 90: 250, 180: 1100}[params["max_days_old"]]
        return super().__call__(url, params=params, timeout=timeout)


def test_date_broadening_does_not_change_the_demand_baseline(tmp_path):
    old = (NOW - timedelta(days=20)).isoformat()
    http = Widening({("data analyst", 1): [raw(1, created=old), raw(2, created=old)]})
    graph = graph_for(tmp_path, FakeLLM([CLEAR]), http, floor_postings=25)
    state = start(graph, CLEAR_TEXT, "b")

    assert max(c["max_days_old"] for c in http.calls) > 30
    assert state["analysis"].baseline_matches == 60
    assert "60 search matches" in state["brief"].hiring_outlook.reason
    assert state["brief"].hiring_outlook.label == Outlook.FAVOURABLE


# ── M7: skill evidence is exported ───────────────────────────────────────────
def test_every_skill_count_can_be_rebuilt_from_the_exported_evidence(tmp_path):
    postings = [raw(1, description="Needs SQL."), raw(2, description="Needs Python."),
                raw(3, description="Needs SQL and Python."), raw(4, description="Nothing.")]
    run = Run(tmp_path, FakeLLM([CLEAR]), FakeAdzuna({("data analyst", 1): postings}))
    run(CLEAR_TEXT, "--thread-id", "s")
    analysis = run.report("s", "evidence.json")["analysis"]

    assert analysis["skill_evidence"] == {"python": ["2", "3"], "sql": ["1", "3"]}
    assert analysis["processed_posting_ids"] == ["1", "2", "3", "4"]
    assert {s["name"]: s["count"] for s in analysis["skills"]} == {"python": 2, "sql": 2}


# ── M8: employer concentration ───────────────────────────────────────────────
def salaried(companies):
    return [posting(pid=str(i), company=c, salary_min=100 + i, salary_max=100 + i,
                    salary_is_predicted=False) for i, c in enumerate(companies)]


def test_salary_stats_measure_employer_concentration():
    stats = salary_stats(salaried(["IBM"] * 14 + ["Momentum"] * 5 + ["a", "b", "c", "d"]), "USD")

    assert stats.employer_count == 6
    assert stats.top_employer == "IBM" and stats.top_employer_count == 14


@pytest.mark.parametrize(
    "companies,concentrated",
    [(["IBM"] * 30 + list("abcdefghij"), True), (["x"] * 20 + ["y"] * 20, True),
     ([f"c{i}" for i in range(40)], False)],
)
def test_a_concentrated_salary_sample_is_disclosed_and_trusted_less(tmp_path, companies, concentrated):
    postings = [raw(i, company={"display_name": c}) for i, c in enumerate(companies, 1)]
    graph = graph_for(tmp_path, FakeLLM([CLEAR]), FakeAdzuna({("data analyst", 1): postings}))
    state = start(graph, CLEAR_TEXT, "m8")
    insight = next(i for i in state["brief"].insights if i.text.startswith("Median disclosed"))

    assert ("Salary concentration" in notes(state)) is concentrated
    assert insight.confidence.value == ("Medium" if concentrated else "High")
    band = state["brief"].recommendations.salary_band
    assert f"{insight.confidence.value} confidence" in band


# ── M9: cache timestamps, expiry and replay ──────────────────────────────────
def client(tmp_path, http, when, offline=False, **config):
    return AdzunaClient(Config(**config), cache_dir=tmp_path, app_id="id", app_key="key",
                        http_get=http, sleep=lambda s: None, offline=offline, now=lambda: when)


def test_a_fresh_cache_entry_is_reused_and_an_old_one_refetched(tmp_path):
    http = FakeHTTP(FakeResponse(), FakeResponse())
    first = client(tmp_path, http, NOW).search(**QUERY)
    soon = client(tmp_path, http, NOW + timedelta(hours=23)).search(**QUERY)
    later = client(tmp_path, http, NOW + timedelta(hours=25)).search(**QUERY)

    assert first.retrieved_at == soon.retrieved_at == NOW.isoformat()
    assert soon.from_cache and not later.from_cache and len(http.calls) == 2
    assert later.retrieved_at == (NOW + timedelta(hours=25)).isoformat()


def test_cached_only_replays_an_old_entry_and_says_when_it_was_fetched(tmp_path):
    client(tmp_path, FakeHTTP(FakeResponse()), NOW).search(**QUERY)
    old = client(tmp_path, FakeHTTP(), NOW + timedelta(days=90), offline=True).search(**QUERY)

    assert old.from_cache and old.stale and old.retrieved_at == NOW.isoformat()


def test_the_brief_discloses_retrieval_date_and_staleness(tmp_path):
    client(tmp_path / "cache", FakeHTTP(FakeResponse(payload={"count": 1, "results": [raw(1)]})),
           NOW - timedelta(days=9)).search("Data Analyst", "Bangalore", "in", max_days_old=30)
    run = Run(tmp_path, FakeLLM([CLEAR]), FakeAdzuna({}), max_broaden=0)
    run(CLEAR_TEXT, "--cached-only", "--thread-id", "r")
    brief, evidence = run.report("r", "brief.json"), run.report("r", "evidence.json")

    text = " | ".join(brief["run_notes"])
    assert "retrieved 2026-12-02" in text and "newer postings are missing" in text
    assert evidence["data_retrieved_at"] == [(NOW - timedelta(days=9)).isoformat()]


# ── M10: quota reservations are atomic across processes ──────────────────────
WORKER = """
import sys
from scout.config import Config
from scout.tools.adzuna import AdzunaClient

class Response:
    status_code = 200
    def json(self):
        return {"count": 0, "results": []}

client = AdzunaClient(Config(max_total_api_calls=5), cache_dir=sys.argv[1], app_id="i",
                      app_key="k", http_get=lambda *a, **k: Response(), sleep=lambda s: None)
made = 0
for n in range(4):
    made += client.search(f"role {sys.argv[2]} {n}", "Pune", "in").api_calls
print(made)
"""


def test_concurrent_processes_cannot_exceed_the_total_budget(tmp_path):
    env = {**os.environ, "PYTHONPATH": os.getcwd()}
    workers = [subprocess.Popen([sys.executable, "-c", WORKER, str(tmp_path), str(i)],
                                stdout=subprocess.PIPE, text=True, env=env) for i in range(6)]
    made = [int(w.communicate(timeout=60)[0].strip()) for w in workers]

    assert sum(made) == 5
    assert json.loads((tmp_path / "usage.json").read_text())["live_calls"] == 5


# ── m7 / m8: hostile or broken external data ─────────────────────────────────
def test_external_text_cannot_inject_markdown_or_unsafe_links(tmp_path):
    bad = raw(1, company={"display_name": "[Click](javascript:alert(1)) <img src=x>\n## Fake"},
              redirect_url="javascript:alert(1)")
    odd = raw(2, redirect_url="https://example.test/a(b) c")
    graph = graph_for(tmp_path, FakeLLM([CLEAR]), FakeAdzuna({("data analyst", 1): [bad, odd]}))
    state = start(graph, CLEAR_TEXT, "md")
    text = render_markdown(state["brief"], state["postings"])

    assert "javascript:" not in text.replace("\\[Click\\](javascript:alert(1))", "")
    assert "](javascript" not in text.replace("\\](javascript", "")
    assert "<img" not in text and "\n## Fake" not in text
    assert "https://example.test/a%28b%29%20c" in text


@pytest.mark.parametrize(
    "row",
    ["not a dict", {"id": "9", "title": "x", "redirect_url": "http://[broken"},
     {"id": "9", "title": "x", "location": {"area": "oops"}},
     {"id": "9", "title": "x", "salary_min": "lots"}, {"id": "9", "title": ["x"]}],
)
def test_one_malformed_record_does_not_abort_the_search(tmp_path, row):
    payload = {"count": 2, "results": [row, raw(1)]}
    result = client(tmp_path, FakeHTTP(FakeResponse(payload=payload)), NOW).search(**QUERY)

    assert result.error is None and "1" in [p.id for p in result.postings]


def test_non_finite_salaries_are_ignored():
    stats = salary_stats([posting(salary_min=float("inf"), salary_max=float("nan"),
                                  salary_is_predicted=False)], "INR")

    assert stats.disclosed_count == 0


def test_a_cache_that_cannot_be_written_still_returns_results(tmp_path, monkeypatch):
    from scout.tools import adzuna

    real = adzuna._write_json

    def fail(path, data):
        if path.name != "usage.json":
            raise OSError("disk full")
        real(path, data)

    monkeypatch.setattr(adzuna, "_write_json", fail)
    result = client(tmp_path, FakeHTTP(FakeResponse()), NOW).search(**QUERY)

    assert result.postings and result.error is None and result.cache_failed


def test_no_live_call_is_made_if_the_quota_ledger_cannot_be_written(tmp_path, monkeypatch):
    from scout.tools import adzuna

    def fail(path, data):
        raise OSError("read only")

    monkeypatch.setattr(adzuna, "_write_json", fail)
    http = FakeHTTP(FakeResponse())
    result = client(tmp_path, http, NOW).search(**QUERY)

    assert result.error == "cache_error" and http.calls == []


# ── other minor findings ─────────────────────────────────────────────────────
def test_the_batch_ceiling_holds_even_if_configured_higher(tmp_path):
    sizes = []

    class Sizing(FakeLLM):
        def with_structured_output(self, schema):
            inner = super().with_structured_output(schema)

            class Recording:
                def invoke(self, messages):
                    if schema.__name__ == "SkillBatch":
                        sizes.append(messages[-1][1].count("### "))
                    return inner.invoke(messages)

            return Recording()

    graph = graph_for(tmp_path, Sizing([CLEAR]), FakeAdzuna({("data analyst", 1): rows(45)}),
                      skill_batch_size=100)
    start(graph, CLEAR_TEXT, "m4")

    assert max(sizes) <= 30 and sum(sizes) == 45


def test_seniority_that_was_not_filtered_is_disclosed(tmp_path):
    llm = FakeLLM([{**CLEAR, "seniority": "Senior"}])
    graph = graph_for(tmp_path, llm, FakeAdzuna({("data analyst", 1): rows(5)}))
    state = start(graph, "Hire a senior Data Analyst in Bangalore", "m3")

    assert "not used to filter" in notes(state)
    assert "all seniority levels" in state["brief"].recommendations.salary_band


def test_stopping_on_an_unanswered_question_names_it(tmp_path):
    llm = FakeLLM([{"role": "Data Analyst", "location": "Bangalore", "country": "in"}])
    graph = graph_for(tmp_path, llm, FakeAdzuna({}), max_llm_calls=1)
    state = start(graph, "Data Analyst, Fintech, Bangalore", "m5")

    assert "exact location" in state["brief"].summary
    assert "missing ." not in state["brief"].summary


def test_an_existing_report_is_not_overwritten_by_accident(tmp_path):
    run = Run(tmp_path, FakeLLM([CLEAR]), FakeAdzuna({("data analyst", 1): rows(3)}))
    assert run(CLEAR_TEXT, "--thread-id", "same") == 0
    before = (run.out_dir / "same" / "brief.json").read_text(encoding="utf-8")

    assert run(CLEAR_TEXT, "--thread-id", "same") == 2
    assert (run.out_dir / "same" / "brief.json").read_text(encoding="utf-8") == before
    assert run(CLEAR_TEXT, "--thread-id", "same", "--overwrite") == 0
