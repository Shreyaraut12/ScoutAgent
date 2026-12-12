"""Final compliance checks: full batching, budget exhaustion, uncertain places, supply."""

import pytest

from scout.analysis.geography import resolve_location
from scout.graph import pending_questions, resume, start
from test_cli import AMBIGUOUS, Run
from test_graph import CLEAR, CLEAR_TEXT, FakeAdzuna, FakeLLM, raw, rows


def graph_for(tmp_path, llm, http, **config):
    return Run(tmp_path, llm, http, **config).make_graph()


def notes(brief):
    return " | ".join(brief.run_notes)


# ── 1. more than 200 postings: every one is analysed, batches are merged ─────
def test_over_200_postings_are_all_analysed_and_merged_within_budget(tmp_path):
    postings = [raw(i, description="Needs SQL." if i <= 115 else "Needs Python.")
                for i in range(1, 231)]
    llm = FakeLLM([CLEAR])
    graph = graph_for(tmp_path, llm, FakeAdzuna({("data analyst", 1): postings}),
                      results_per_page=250)
    state = start(graph, CLEAR_TEXT, "big")

    assert {s.name: s.count for s in state["analysis"].skills} == {"python": 115, "sql": 115}
    assert state["analysis"].skills_analysed == 230
    assert llm.calls.count("SkillBatch") > 1
    assert len(llm.calls) <= 16
    assert "Skills were" not in notes(state["brief"])


def test_postings_the_model_skips_are_disclosed_as_not_analysed(tmp_path):
    class Skips(FakeLLM):
        def with_structured_output(self, schema):
            inner = super().with_structured_output(schema)

            class Dropping:
                def invoke(self, messages):
                    out = inner.invoke(messages)
                    if schema.__name__ == "SkillBatch":
                        out.postings = out.postings[:-1]
                    return out

            return Dropping()

    graph = graph_for(tmp_path, Skips([CLEAR]), FakeAdzuna({("data analyst", 1): rows(5)}))
    brief = start(graph, CLEAR_TEXT, "skip")["brief"]

    assert "Skills were analysed for only 4 of 5 postings" in brief.summary


# ── 2. LLM budget exhaustion: honest and usable ──────────────────────────────
def test_no_budget_stops_at_once_and_says_why(tmp_path):
    http = FakeAdzuna({})
    graph = graph_for(tmp_path, FakeLLM([CLEAR]), http, max_llm_calls=0)
    state = start(graph, CLEAR_TEXT, "zero")

    assert pending_questions(state) == []  # an answer could not be processed anyway
    assert "call budget" in state["brief"].summary
    assert http.calls == []


@pytest.mark.parametrize("limit,read", [(1, 0), (3, 30)])
def test_exhausted_budget_still_reports_the_computed_facts_and_the_gap(tmp_path, limit, read):
    graph = graph_for(tmp_path, FakeLLM([CLEAR]), FakeAdzuna({("data analyst", 1): rows(40)}),
                      max_llm_calls=limit)
    brief = start(graph, CLEAR_TEXT, "low")["brief"]

    assert "40 unique postings" in brief.summary and "Median disclosed salary" in brief.summary
    assert f"Skills were analysed for only {read} of 40 postings" in brief.summary
    assert read or brief.recommendations.top_skills == []
    assert f"call budget of {limit} was reached" in notes(brief)


def test_budget_ending_during_clarification_does_not_loop(tmp_path):
    graph = graph_for(tmp_path, FakeLLM([{"role": "Data Analyst"}]), FakeAdzuna({}),
                      max_llm_calls=1)
    state = start(graph, "I need a data analyst", "mid")

    assert pending_questions(state) == []
    assert "call budget" in state["brief"].summary


# ── 3. uncertain places are asked about, never silently narrowed or widened ──
@pytest.mark.parametrize(
    "text,model_says",
    [
        ("Data Analyst, Fintech, Bangalore", "Bangalore"),
        ("Data Analyst, Koramangala, Bangalore", "Bangalore"),
        ("Data Analyst, Bangalore, Whitefield", "Bangalore"),
        ("Data Analyst in South Bangalore", "Bangalore"),
        ("Data Analyst in South Bengaluru", "Bangalore"),
        ("Data Analyst Austin TX", "Texas"),
        ("Data Analyst in Bangalore or mysuru", "Bangalore"),
    ],
)
def test_unclear_places_are_not_resolved_silently(text, model_says):
    location, _ = resolve_location([text], model_says, "Data Analyst")

    assert location is None


@pytest.mark.parametrize(
    "text,model_says,expected",
    [
        ("Data Analyst, Austin, Texas", "Texas", "Austin, Texas"),
        ("data analyst bangalore", "Bangalore", "Bangalore"),
        ("We need a Data Analyst in Bangalore, urgently", "Bangalore", "Bangalore"),
        ("Data Analyst in Bangalore with SQL and Python", "Bangalore", "Bangalore"),
    ],
)
def test_clear_places_are_not_questioned(text, model_says, expected):
    assert resolve_location([text], model_says, "Data Analyst") == (expected, [])


@pytest.mark.parametrize(
    "answer", ["Bangalore", "Koramangala, Bangalore", "South Bangalore"]
)
def test_the_answer_is_taken_exactly_as_given(answer):
    model_says = "Bangalore"
    request = "Data Analyst, Koramangala, Bangalore"
    location, others = resolve_location([answer, request], model_says, "Data Analyst")

    assert (location, others) == (answer, [])


def test_unclear_location_pauses_and_the_answer_settles_it(tmp_path):
    llm = FakeLLM([{"role": "Data Analyst", "location": "Bangalore", "country": "in"}])
    http = FakeAdzuna({("data analyst", 1): rows(3)})
    graph = graph_for(tmp_path, llm, http)

    paused = start(graph, "Data Analyst, Fintech, Bangalore", "u")
    assert "exact location" in " ".join(pending_questions(paused)) and http.calls == []
    state = resume(graph, "Bangalore", "u")

    assert state["parsed"].location == "Bangalore"
    assert len(state["postings"]) == 3


# ── 4. candidate supply is always acknowledged as unknown ────────────────────
@pytest.mark.parametrize(
    "llm,pages,answers",
    [
        ([CLEAR], {("data analyst", 1): rows(3)}, []),
        ([CLEAR], {}, []),
        ([{"role": "Data Analyst"}], {}, ["not sure", "not sure"]),
    ],
)
def test_every_brief_says_candidate_supply_is_unknown(tmp_path, llm, pages, answers):
    graph = graph_for(tmp_path, FakeLLM(llm), FakeAdzuna(pages))
    state = start(graph, CLEAR_TEXT if not answers else "I need a data analyst", "s")
    for answer in answers:
        state = resume(graph, answer, "s")
    brief = state["brief"]

    assert "Candidate supply is unknown" in brief.summary
    assert "candidate supply is unknown" in brief.hiring_outlook.basis
