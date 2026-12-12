"""
End-to-end graph tests. The LLM is scripted and HTTP is faked (the real Adzuna
client, cache and analysis code run), so no network and no quota.
"""

import logging
from datetime import datetime, timezone

import pytest
from langchain_core.messages import AIMessage

from scout.config import Config
from scout.graph import build_graph, pending_questions, resume, start
from scout.nodes.write import render_markdown
from scout.state import Confidence, Outlook
from scout.tools.adzuna import AdzunaClient

NOW = datetime(2026, 12, 11, tzinfo=timezone.utc)
AREAS = {"Bangalore": ["India", "Karnataka", "Bangalore"], "Texas": ["US", "Texas", "Dallas"]}


def raw(i, title="Data Analyst", place="Bangalore", **extra):
    return {
        "id": str(i), "title": title,
        "company": {"display_name": "Acme" if i % 2 else "Beta"},
        "location": {"display_name": place, "area": AREAS[place]},
        "description": "Needs SQL and Python.",
        "salary_min": 100 * i, "salary_max": 100 * i, "salary_is_predicted": "0",
        "created": "2026-12-01T00:00:00Z",
        "redirect_url": f"https://example.test/{i}",
        **extra,
    }


class Response:
    def __init__(self, status, payload):
        self.status_code, self.payload = status, payload

    def json(self):
        return self.payload


class FakeAdzuna:
    """HTTP fake: `pages` maps (what, page) to result rows."""

    def __init__(self, pages, count=None, status=200):
        self.pages, self.count, self.status = pages, count, status
        self.calls = []

    def __call__(self, url, params=None, timeout=None):
        page = int(url.rsplit("/", 1)[1])
        self.calls.append({**params, "page": page, "url": url})
        rows = self.pages.get((params["what"].lower(), page), [])
        count = len(rows) if self.count is None else self.count
        return Response(self.status, {"count": count, "results": rows})


class FakeLLM:
    """Answers each structured schema from a script; the last entry repeats."""

    def __init__(self, parses, variants=(), summary="The market was reviewed.",
                 skills=("SQL", "Python"), tool_args=None):
        self.parses = list(parses)
        self.variants, self.summary, self.skills = list(variants), summary, list(skills)
        self.tool_args = tool_args
        self.calls = []

    def make(self, config, fallback=False):
        return self

    def with_structured_output(self, schema):
        llm = self

        class Structured:
            def invoke(self, messages):
                llm.calls.append(schema.__name__)
                text = messages[-1][1]
                if schema.__name__ == "ParsedRequest":
                    parsed = llm.parses.pop(0) if len(llm.parses) > 1 else llm.parses[0]
                    return schema(**parsed)
                if schema.__name__ == "TitleVariants":
                    return schema(titles=llm.variants)
                if schema.__name__ == "SkillBatch":
                    ids = [line.split()[1] for line in text.splitlines() if line.startswith("### ")]
                    return schema(postings=[{"posting_id": i, "skills": llm.skills} for i in ids])
                return schema(summary=llm.summary)

        return Structured()

    def bind_tools(self, tools):
        llm = self

        class Bound:
            def invoke(self, messages):
                llm.calls.append("tool")
                if llm.tool_args is None:
                    return AIMessage(content="no tool call")
                call = {"name": "search_jobs", "args": llm.tool_args, "id": "c1", "type": "tool_call"}
                return AIMessage(content="", tool_calls=[call])

        return Bound()


CLEAR = {"role": "Data Analyst", "location": "Bangalore", "country": "in"}
CLEAR_TEXT = "Hire a Data Analyst in Bangalore"


@pytest.fixture
def make_graph(tmp_path):
    def build(llm, http, keys=("id", "key"), **config):
        cfg = Config(**{"floor_postings": 3, **config})
        return build_graph(
            cfg,
            make_llm=llm.make,
            make_provider=lambda c: AdzunaClient(
                c, cache_dir=tmp_path, app_id=keys[0], app_key=keys[1],
                http_get=http, sleep=lambda s: None,
            ),
            now=lambda: NOW,
        )

    return build


def rows(n, start_at=1, **kw):
    return [raw(i, **kw) for i in range(start_at, start_at + n)]


def notes(state):
    return " | ".join(state["brief"].run_notes)


# ── clear request ────────────────────────────────────────────────────────────
def test_clear_request_goes_straight_to_an_evidence_backed_brief(make_graph):
    llm = FakeLLM([CLEAR])
    http = FakeAdzuna({("data analyst", 1): rows(12)}, count=640)
    state = start(make_graph(llm, http), CLEAR_TEXT, "t1")

    assert pending_questions(state) == []
    brief = state["brief"]
    assert set(type(brief).model_fields) == {
        "summary", "insights", "recommendations", "hiring_outlook", "run_notes"
    }
    assert state["analysis"].unique_postings_analysed == 12
    assert state["analysis"].salary.median == 650
    assert state["analysis"].salary.currency == "INR"
    assert [(s.name, s.count) for s in state["analysis"].skills] == [("python", 12), ("sql", 12)]
    assert brief.recommendations.top_skills == ["python", "sql"]
    assert "INR" in brief.recommendations.salary_band
    assert brief.hiring_outlook.label == Outlook.COMPETITIVE  # 640 matches, fresh postings
    ids = {p.id for p in state["postings"]}
    for insight in brief.insights:
        assert insight.evidence_ids and set(insight.evidence_ids) <= ids
        assert insight.confidence in Confidence
    assert "live" in notes(state)
    assert len(http.calls) == 1
    assert "https://example.test/" in render_markdown(brief, state["postings"])


# ── ambiguous request: interrupt / resume ────────────────────────────────────
def test_ambiguous_request_pauses_and_resumes_on_the_same_thread(make_graph):
    llm = FakeLLM([
        {"role": "Engineer", "location": "Texas", "country": "us"},
        {"role": "Software Engineer", "location": "Texas", "country": "us"},
    ])
    http = FakeAdzuna({("software engineer", 1): rows(4, title="Software Engineer", place="Texas")})
    graph = make_graph(llm, http)

    paused = start(graph, "Engineer, Texas", "t2")
    assert pending_questions(paused) and http.calls == []

    done = resume(graph, ["Software engineer"], "t2")

    assert pending_questions(done) == []
    assert done["parsed"].role == "Software Engineer"
    assert done["analysis"].unique_postings_analysed == 4
    assert done["analysis"].salary.currency == "USD"
    assert "Asked" in notes(done)


def test_vague_answers_are_re_asked_once_then_stop_without_searching(make_graph):
    llm = FakeLLM([{"role": "Data Analyst"}])
    http = FakeAdzuna({})
    graph = make_graph(llm, http)

    state = start(graph, "I need a data analyst", "t3")
    state = resume(graph, "not sure", "t3")
    assert pending_questions(state)  # asked again
    state = resume(graph, "anywhere", "t3")

    assert pending_questions(state) == []
    assert http.calls == []
    assert "location" in state["brief"].summary
    assert state["brief"].hiring_outlook.label is None
    assert state["brief"].insights == []


def test_broad_role_that_the_user_keeps_is_searched_after_one_re_ask(make_graph):
    llm = FakeLLM([{"role": "Engineer", "location": "Texas", "country": "us"}])
    http = FakeAdzuna({("engineer", 1): rows(3, title="Engineer", place="Texas")})
    graph = make_graph(llm, http)

    start(graph, "Engineer, Texas", "t4")
    resume(graph, "just engineer", "t4")
    state = resume(graph, "all engineering disciplines", "t4")

    assert state["analysis"].unique_postings_analysed == 3
    assert "broad" in notes(state)


@pytest.mark.parametrize(
    "parsed",
    [
        {"role": "Data Analyst", "location": "London", "country": "gb"},   # invented location
        {"role": "Product Manager", "location": "Bangalore", "country": "in"},  # invented role
        {"role": "Data Analyst", "location": "Bangalore", "country": "jp"},  # unsupported
    ],
)
def test_values_the_user_never_gave_are_not_accepted(make_graph, parsed):
    http = FakeAdzuna({})
    state = start(make_graph(FakeLLM([parsed]), http), CLEAR_TEXT, "t5")

    assert pending_questions(state)
    assert http.calls == []


@pytest.mark.parametrize(
    "name,code", [("India", "in"), ("United States", "us"), ("USA", "us"), ("UK", "gb")]
)
def test_country_names_from_the_model_become_adzuna_codes(make_graph, name, code):
    llm = FakeLLM([{**CLEAR, "country": name}])
    state = start(make_graph(llm, FakeAdzuna({})), CLEAR_TEXT, "t5b")

    assert pending_questions(state) == []
    assert state["parsed"].country == code


def test_abbreviations_the_user_typed_count_as_given(make_graph):
    llm = FakeLLM([{"role": "Data Analyst", "location": "Austin, Texas", "country": "us"}])
    state = start(make_graph(llm, FakeAdzuna({})), "Data analyst in Austin, TX", "t6")

    assert pending_questions(state) == []


# ── model-driven tool calling, held to the approved scope ────────────────────
def test_model_drives_the_search_tool(make_graph):
    llm = FakeLLM([CLEAR], tool_args={"what": "Data Analyst", "where": "Bangalore", "country": "in"})
    state = start(make_graph(llm, FakeAdzuna({("data analyst", 1): rows(3)})), CLEAR_TEXT, "t7")

    assert "tool" in llm.calls
    assert "chosen by the model" in notes(state)


def test_out_of_scope_tool_arguments_are_replaced_with_approved_ones(make_graph):
    llm = FakeLLM([CLEAR], tool_args={"what": "CEO", "where": "India", "country": "us"})
    http = FakeAdzuna({("data analyst", 1): rows(3)})
    state = start(make_graph(llm, http), CLEAR_TEXT, "t8")

    assert [(c["what"], c["where"]) for c in http.calls] == [("Data Analyst", "Bangalore")]
    assert "/jobs/in/" in http.calls[0]["url"]
    assert "outside the approved" in notes(state)


# ── broadening ───────────────────────────────────────────────────────────────
def test_broadening_runs_at_most_twice_and_never_changes_location(make_graph):
    llm = FakeLLM([CLEAR], variants=["Data Analytics Analyst", "Data Reporting Analyst",
                                     "Data Insights Analyst"])
    http = FakeAdzuna({("data analyst", 1): rows(1)})
    state = start(make_graph(llm, http, floor_postings=10, max_broaden=5), CLEAR_TEXT, "t9")

    assert [c["what"] for c in http.calls] == [
        "Data Analyst", "Data Analytics Analyst", "Data Reporting Analyst"
    ]
    assert {c["where"] for c in http.calls} == {"Bangalore"}
    assert state["retry_count"] == 2
    assert state["analysis"].unique_postings_analysed == 1
    assert "Broadened" in notes(state)


def test_variants_that_change_the_role_are_rejected(make_graph):
    llm = FakeLLM([CLEAR], variants=["Data Engineer", "Business Analyst"])
    http = FakeAdzuna({("data analyst", 1): rows(1)}, count=200)
    state = start(make_graph(llm, http, floor_postings=10), CLEAR_TEXT, "t10")

    assert state["search_plan"].title_variants == ["Data Analyst"]
    # the only way left to widen is the next page of the same query
    assert [(c["what"], c["page"]) for c in http.calls] == [("Data Analyst", 1), ("Data Analyst", 2)]


def test_duplicates_across_searches_and_irrelevant_titles_are_removed(make_graph):
    llm = FakeLLM([CLEAR], variants=["Data Analytics Analyst"])
    http = FakeAdzuna({
        ("data analyst", 1): rows(2) + [raw(9, title="Sales Manager")],
        ("data analytics analyst", 1): rows(3),
    })
    state = start(make_graph(llm, http, floor_postings=10), CLEAR_TEXT, "t11")

    assert [p.id for p in state["postings"]] == ["1", "2", "3"]
    assert state["dropped_irrelevant"] == 1


@pytest.mark.parametrize("status", [429, 401])
def test_quota_or_auth_failure_ends_the_search_honestly(make_graph, status):
    llm = FakeLLM([CLEAR], variants=["Data Analytics Analyst"])
    http = FakeAdzuna({}, status=status)
    state = start(make_graph(llm, http), CLEAR_TEXT, "t12")

    assert len(http.calls) == 1
    assert state["analysis"].unique_postings_analysed == 0
    assert state["analysis"].salary.median is None
    assert state["brief"].hiring_outlook.label is None
    assert state["brief"].recommendations.salary_band is None
    assert "not available" in state["brief"].summary
    assert "failed" in notes(state)


def test_live_call_budget_covers_the_whole_run(make_graph):
    llm = FakeLLM([CLEAR], variants=["Data Analytics Analyst"])
    http = FakeAdzuna({})
    state = start(make_graph(llm, http, max_api_calls=1), CLEAR_TEXT, "t13")

    assert len(http.calls) == 1
    assert state["api_calls_made"] == 1


# ── evidence guards on LLM output ────────────────────────────────────────────
def test_skills_absent_from_the_posting_text_are_discarded(make_graph):
    llm = FakeLLM([CLEAR], skills=["SQL", "Kubernetes"])
    state = start(make_graph(llm, FakeAdzuna({("data analyst", 1): rows(3)})), CLEAR_TEXT, "t14")

    assert [s.name for s in state["analysis"].skills] == ["sql"]


def test_job_titles_are_not_reported_as_skills(make_graph):
    llm = FakeLLM([CLEAR], skills=["SQL", "Data Analyst"])
    state = start(make_graph(llm, FakeAdzuna({("data analyst", 1): rows(3)})), CLEAR_TEXT, "t14b")

    assert [s.name for s in state["analysis"].skills] == ["sql"]


@pytest.mark.parametrize(
    "summary,kept",
    [("Demand looks steady across 3 postings.", True),
     ("There are 90,000 openings and pay is 25 lakh.", False)],
)
def test_summary_with_numbers_python_did_not_compute_is_replaced(make_graph, summary, kept):
    llm = FakeLLM([CLEAR], summary=summary)
    state = start(make_graph(llm, FakeAdzuna({("data analyst", 1): rows(3)})), CLEAR_TEXT, "t15")

    assert (state["brief"].summary == summary) is kept


def test_llm_call_budget_is_respected(make_graph):
    llm = FakeLLM([CLEAR])
    http = FakeAdzuna({("data analyst", 1): rows(40)})
    state = start(make_graph(llm, http, max_llm_calls=5, skill_batch_size=10), CLEAR_TEXT, "t16")

    assert len(llm.calls) <= 5
    assert state["llm_calls_made"] == len(llm.calls)
    assert llm.calls[-1] == "BriefSummary"  # a call is reserved for the writer
    assert "Skills were extracted from" in notes(state)


def test_unavailable_llm_degrades_to_questions_then_a_graceful_stop(make_graph):
    class Down(FakeLLM):
        def make(self, config, fallback=False):
            raise RuntimeError("secret-bearing provider error")

    graph = make_graph(Down([CLEAR]), FakeAdzuna({}))
    start(graph, CLEAR_TEXT, "t17")
    resume(graph, CLEAR_TEXT, "t17")
    state = resume(graph, CLEAR_TEXT, "t17")

    assert state["brief"].hiring_outlook.label is None
    assert "language model" in notes(state).lower()
    assert "secret-bearing" not in notes(state)


# ── threads + checkpoints ────────────────────────────────────────────────────
def test_threads_are_independent_and_misuse_is_refused(make_graph):
    llm = FakeLLM([{"role": "Data Analyst"}])
    graph = make_graph(llm, FakeAdzuna({}))
    start(graph, "I need a data analyst", "a")

    with pytest.raises(ValueError):
        resume(graph, "Pune", "b")  # nothing paused there
    with pytest.raises(ValueError):
        start(graph, "I need a data analyst", "a")  # would mix two requests


def test_checkpointed_models_deserialize_without_warnings(make_graph, caplog):
    llm = FakeLLM([{"role": "Engineer", "location": "Texas", "country": "us"}, CLEAR])
    graph = make_graph(llm, FakeAdzuna({("data analyst", 1): rows(3)}))

    with caplog.at_level(logging.WARNING):
        start(graph, "Engineer, Texas", "c")
        resume(graph, CLEAR_TEXT, "c")
        graph.get_state({"configurable": {"thread_id": "c"}})

    assert "unregistered" not in caplog.text.lower()
