"""
Regression tests for the bugs found in the compliance review. Offline: scripted
LLM, fake HTTP, real graph / client / analysis.
"""

import pytest

from scout.analysis.geography import resolve_location
from scout.analysis.dates import requested_max_days
from scout.config import Config
from scout.graph import pending_questions, resume, start
from scout.llm import safe_structured_invoke
from scout.nodes.write import interpretation_is_qualitative
from scout.state import RoleQuery
from test_cli import Run
from test_graph import CLEAR, CLEAR_TEXT, FakeAdzuna, FakeLLM, raw, rows


def notes(state):
    return " | ".join(state["brief"].run_notes)


def graph_for(tmp_path, llm, http, **config):
    return Run(tmp_path, llm, http, **config).make_graph()


# ── 1. exact geographical scope ──────────────────────────────────────────────
@pytest.mark.parametrize(
    "text,model_says,role,expected",
    [
        ("Data Analyst, Austin, Texas", "Texas", "Data Analyst", "Austin, Texas"),
        ("Data Analyst, Austin, Texas", "Austin", "Data Analyst", "Austin, Texas"),
        ("Hire a data analyst in Austin, TX", "Texas", "Data Analyst", "Austin, Texas"),
        ("data analyst, austin, texas, usa", "USA", "Data Analyst", "austin, texas, USA"),
        ("Data Analyst in Koramangala, Bangalore, India", "India", "Data Analyst",
         "Koramangala, Bangalore, India"),
        ("Data Analyst in Bangalore, Karnataka", "Bangalore", "Data Analyst", "Bangalore, Karnataka"),
        ("Data Analyst, Bangalore, remote", "Bangalore", "Data Analyst", "Bangalore"),
        ("Engineer, Texas", "Texas", "Engineer", "Texas"),
        ("Data Analyst, fintech, Bangalore", "Bangalore", "Data Analyst", "Bangalore"),
        ("We need a Data Analyst in Bangalore, urgently", "Bangalore", "Data Analyst", "Bangalore"),
    ],
)
def test_location_keeps_the_scope_the_user_wrote(text, model_says, role, expected):
    location, others = resolve_location([text], model_says, role)

    assert others == []
    assert location.lower() == expected.lower()


# ── 2. several locations are never silently reduced to one ───────────────────
@pytest.mark.parametrize(
    "text,model_says",
    [
        ("Data Analyst in Bangalore or Pune", "Bangalore"),
        ("Data Analyst in Bangalore or Pune", "Pune"),
        ("Data Analyst in Bangalore and Pune", "Bangalore, Pune"),
        ("Data Analyst in Bangalore/Pune", "Bangalore"),
        ("Data Analyst, Bangalore or in Pune", "Bangalore or Pune"),
        ("Data Analyst, Bangalore, Pune", "Bangalore"),
        ("Data Analyst, Austin, Texas or Denver, Colorado", "Austin, Texas"),
    ],
)
def test_multiple_locations_are_reported_not_chosen(text, model_says):
    location, others = resolve_location([text], model_says, "Data Analyst")

    assert location is None
    assert len(others) >= 2


def test_a_negated_location_is_not_searched():
    location, _ = resolve_location(["Data Analyst, not in Bangalore"], "Bangalore", "Data Analyst")

    assert location is None


def test_the_answer_naming_one_market_settles_it(tmp_path):
    llm = FakeLLM([{"role": "Data Analyst", "location": "Bangalore", "country": "in"}])
    http = FakeAdzuna({("data analyst", 1): rows(3)})
    graph = graph_for(tmp_path, llm, http)

    paused = start(graph, "Data Analyst in Bangalore or Pune", "m")
    assert any("Bangalore" in q and "Pune" in q for q in pending_questions(paused))
    assert http.calls == []
    state = resume(graph, "Bangalore", "m")

    assert state["parsed"].location == "Bangalore"
    assert {c["where"] for c in http.calls} == {"Bangalore"}


def test_answering_both_never_picks_one_for_the_user(tmp_path):
    llm = FakeLLM([{"role": "Data Analyst", "location": "Bangalore", "country": "in"}])
    http = FakeAdzuna({})
    graph = graph_for(tmp_path, llm, http)

    start(graph, "Data Analyst in Bangalore or Pune", "b")
    resume(graph, "both", "b")
    state = resume(graph, "both", "b")

    assert http.calls == []
    assert "location" in state["brief"].summary


# ── 3. quantitative statements come only from Python ─────────────────────────
@pytest.mark.parametrize(
    "text",
    ["IBM has 46 postings.", "Ninety firms are hiring.", "Pay is highest at IBM.",
     "Half of employers want SQL.", "Several firms are hiring.", "Demand is growing.",
     "Qualified candidates are scarce.", "There is a shortage of talent.", "One firm leads.", ""],
)
def test_interpretation_with_quantities_or_unmeasured_claims_is_rejected(text):
    assert interpretation_is_qualitative(text) is False


def test_plain_qualitative_interpretation_is_accepted():
    assert interpretation_is_qualitative("Employers look for query and scripting ability.")


@pytest.mark.parametrize(
    "written", ["Alpha has 1 posting and Beta has 2.", "Employers want strong querying ability."]
)
def test_summary_numbers_are_written_by_python(tmp_path, written):
    llm = FakeLLM([CLEAR], summary=written)
    graph = graph_for(tmp_path, llm, FakeAdzuna({("data analyst", 1): rows(3)}))
    summary = start(graph, CLEAR_TEXT, "s")["brief"].summary

    assert summary.startswith("3 unique postings matched 'Data Analyst' in Bangalore")
    assert "INR 200 per year" in summary
    assert ("Model interpretation (not verified): Employers want" in summary) is written.startswith("Employers")
    assert "Alpha" not in summary


def test_the_summary_model_is_given_no_numbers(tmp_path):
    seen = []

    class Spy(FakeLLM):
        def with_structured_output(self, schema):
            inner = super().with_structured_output(schema)

            class Recording:
                def invoke(self, messages):
                    if schema.__name__ == "Interpretation":
                        seen.append(messages[-1][1])
                    return inner.invoke(messages)

            return Recording()

    graph = graph_for(tmp_path, Spy([CLEAR]), FakeAdzuna({("data analyst", 1): rows(3)}))
    start(graph, CLEAR_TEXT, "n")

    assert seen and not any(ch.isdigit() for ch in seen[0])


# ── 4. date range ────────────────────────────────────────────────────────────
OLD, RECENT, OLDER = "2026-09-25T00:00:00Z", "2026-12-01T00:00:00Z", "2026-07-01T00:00:00Z"


def test_stale_and_undated_postings_are_excluded_and_disclosed(tmp_path):
    postings = rows(3) + [raw(7, created=OLDER), raw(8, created=None)]
    http = FakeAdzuna({("data analyst", 1): postings})
    state = start(graph_for(tmp_path, FakeLLM([CLEAR]), http, max_broaden=0), CLEAR_TEXT, "d")

    assert http.calls[0]["max_days_old"] == 30
    assert [p.id for p in state["postings"]] == ["1", "2", "3"]
    assert "last 30 days" in notes(state)
    assert "2 postings outside the date range" in notes(state)


def test_too_few_recent_postings_widens_the_dates_at_most_twice(tmp_path):
    postings = [raw(1), raw(2, created=OLD), raw(3, created=OLDER)]
    http = FakeAdzuna({("data analyst", 1): postings})
    state = start(graph_for(tmp_path, FakeLLM([CLEAR]), http, floor_postings=10), CLEAR_TEXT, "w")

    assert [c["max_days_old"] for c in http.calls] == [30, 90, 180]
    assert state["retry_count"] == 2
    assert [p.id for p in state["postings"]] == ["1", "2", "3"]  # admitted as the range widened
    assert "Widened the date range to the last 90 days" in notes(state)
    assert "last 180 days" in notes(state)
    assert {c["where"] for c in http.calls} == {"Bangalore"}


def test_a_title_retry_still_leaves_a_retry_for_the_date_range(tmp_path):
    llm = FakeLLM([CLEAR], variants=["Data Analytics Analyst", "Data Ops Analyst"])
    http = FakeAdzuna({})
    start(graph_for(tmp_path, llm, http, floor_postings=10), CLEAR_TEXT, "v")

    assert [(c["what"], c["max_days_old"]) for c in http.calls] == [
        ("Data Analyst", 30), ("Data Analytics Analyst", 30), ("Data Analyst", 90)]


@pytest.mark.parametrize(
    "text,days",
    [("Data Analyst in Bangalore, posted in the last 14 days", 14),
     ("jobs from the past 2 weeks", 14), ("last 3 months", 90), ("Data Analyst, Bangalore", None),
     ("5 years experience", None)],
)
def test_requested_date_range_is_read_from_the_request(text, days):
    assert requested_max_days(text) == days


def test_a_date_range_the_user_gave_is_never_widened(tmp_path):
    http = FakeAdzuna({("data analyst", 1): [raw(1), raw(2, created=OLD)]})
    text = CLEAR_TEXT + ", posted in the last 14 days"
    state = start(graph_for(tmp_path, FakeLLM([CLEAR]), http, floor_postings=10), text, "f")

    assert {c["max_days_old"] for c in http.calls} == {14}
    assert [p.id for p in state["postings"]] == ["1"]


def test_cached_only_applies_the_date_range_to_an_undated_cache(tmp_path):
    run = Run(tmp_path, FakeLLM([CLEAR]), FakeAdzuna({("data analyst", 1): [raw(1), raw(2, created=OLD)]}),
              max_broaden=0)
    from scout.tools.adzuna import AdzunaClient
    AdzunaClient(run.config, cache_dir=run.cache, app_id="i", app_key="k",
                 http_get=run.http).search("Data Analyst", "Bangalore", "in")  # no date filter

    assert run(CLEAR_TEXT, "--thread-id", "c", "--cached-only") == 0
    evidence = run.report("c", "evidence.json")
    assert [p["id"] for p in evidence["postings"]] == ["1"]
    assert evidence["analysis"]["query_match_counts"] == {}  # that count was for another range


# ── 5. skills ────────────────────────────────────────────────────────────────
def test_generic_marketing_and_unsupported_skills_are_dropped(tmp_path):
    junk = ["software", "cloud-native", "AI-powered", "design", "diverse technologies",
            "analysis and reporting capabilities", "innovation", "data", "Tableau"]
    description = "SQL and Python. " + ". ".join(junk[:-1])
    llm = FakeLLM([CLEAR], skills=["SQL", "Python", *junk])
    http = FakeAdzuna({("data analyst", 1): rows(3, description=description)})
    state = start(graph_for(tmp_path, llm, http), CLEAR_TEXT, "k")

    assert [s.name for s in state["analysis"].skills] == ["python", "sql"]


# ── 6. validation retry before fallback ──────────────────────────────────────
def scripted(*outcomes):
    remaining, used = list(outcomes), []

    class Model:
        def with_structured_output(self, schema):
            return self

        def invoke(self, prompt):
            outcome = remaining.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

    def make(cfg, fallback=False):
        used.append("fallback" if fallback else "primary")
        return Model()

    return make, used


@pytest.mark.parametrize("malformed", [ValueError("malformed"), None])
def test_malformed_output_is_retried_once_before_the_fallback(malformed):
    make, used = scripted(malformed, malformed, "ok")

    out = safe_structured_invoke(RoleQuery, "x", Config(), _make=make)

    assert out == "ok" and used == ["primary", "primary", "fallback"]


def test_an_auth_error_is_not_retried():
    class Auth(Exception):
        status_code = 401

    make, used = scripted(Auth(), Auth())

    assert safe_structured_invoke(RoleQuery, "x", Config(), _make=make) is None
    assert used == ["primary", "fallback"]


@pytest.mark.parametrize("limit", [1, 2, 3])
def test_validation_retries_stay_inside_the_llm_budget(tmp_path, limit):
    class Broken(FakeLLM):
        def with_structured_output(self, schema):
            llm = self

            class Bad:
                def invoke(self, messages):
                    llm.calls.append(schema.__name__)
                    raise ValueError("malformed")

            return Bad()

    llm = Broken([CLEAR])
    graph = graph_for(tmp_path, llm, FakeAdzuna({}), max_llm_calls=limit)
    state = start(graph, CLEAR_TEXT, "r")
    while pending_questions(state):
        state = resume(graph, CLEAR_TEXT, "r")

    assert len(llm.calls) <= limit


# ── mandatory edge case: more than 200 postings ──────────────────────────────
def test_more_than_200_postings_are_batched_and_all_counted(tmp_path):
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

    llm = Sizing([CLEAR])
    http = FakeAdzuna({("data analyst", 1): rows(230)}, count=5000)
    graph = graph_for(tmp_path, llm, http, results_per_page=250)
    state = start(graph, CLEAR_TEXT, "big")

    analysis = state["analysis"]
    assert analysis.unique_postings_analysed == 230
    assert analysis.salary.disclosed_count == 230
    assert len(sizes) > 1 and sum(sizes) == 230 and max(sizes) <= 30
    assert analysis.skills_analysed == 230
    assert len(llm.calls) <= Config().max_llm_calls
    assert "Skills were extracted from" not in notes(state)
    assert state["brief"].summary.startswith("230 unique postings")


def test_rare_skills_are_not_turned_into_a_general_interpretation(tmp_path):
    postings = [raw(i, description="Nothing named.") for i in range(1, 20)] + [raw(20)]
    llm = FakeLLM([CLEAR], summary="Employers want strong querying ability.")
    graph = graph_for(tmp_path, llm, FakeAdzuna({("data analyst", 1): postings}))
    brief = start(graph, CLEAR_TEXT, "rare")["brief"]

    assert "Interpretation" not in llm.calls
    assert "Interpretation" not in brief.summary
    assert any("too scattered" in note for note in brief.run_notes)
