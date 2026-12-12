"""
End-to-end through the CLI: real graph, cache and analysis; scripted LLM and fake
HTTP. No network, no quota.
"""

import json
import re
from statistics import median, quantiles

import pytest
import requests

from scout import cli
from scout.config import Config
from scout.graph import build_graph, pending_questions, resume, start
from scout.llm import make_llm
from scout.tools.adzuna import AdzunaClient
from test_graph import CLEAR, CLEAR_TEXT, NOW, FakeAdzuna, FakeLLM, raw, rows

SECTIONS = ["summary", "insights", "recommendations", "hiring_outlook", "run_notes"]
HEADINGS = ["## Summary", "## Insights", "## Recommendations", "## Hiring outlook", "## Run notes"]
AMBIGUOUS = [
    {"role": "Engineer", "location": "Texas", "country": "us"},
    {"role": "Software Engineer", "location": "Texas", "country": "us"},
]


class Run:
    """Drives cli.main and records what it printed and asked."""

    def __init__(self, tmp_path, llm, http, replies=(), **config):
        self.out_dir = tmp_path / "reports"
        self.cache = tmp_path / "cache"
        self.llm, self.http = llm, http
        self.replies, self.printed, self.asked = list(replies), [], []
        self.config = Config(**{"floor_postings": 3, **config})

    def make_graph(self, config=None, **overrides):
        defaults = {
            "make_llm": self.llm.make,
            "make_provider": lambda c: AdzunaClient(
                c, cache_dir=self.cache, app_id="id", app_key="key",
                http_get=self.http, sleep=lambda s: None),
            "now": lambda: NOW,
        }
        if "make_provider" in overrides:  # cached-only: keep the test cache directory
            chosen = overrides.pop("make_provider")
            defaults["make_provider"] = lambda c: chosen(c, cache_dir=self.cache)
        return build_graph(self.config, **{**defaults, **overrides})

    def ask(self, prompt):
        self.asked.append(prompt)
        if not self.replies:
            raise EOFError
        return self.replies.pop(0)

    def __call__(self, *argv):
        return cli.main(
            [*argv, "--out", str(self.out_dir)],
            ask=self.ask, out=lambda s="": self.printed.append(str(s)), make_graph=self.make_graph)

    @property
    def text(self):
        return "\n".join(self.printed)

    def report(self, thread_id, name):
        content = (self.out_dir / thread_id / name).read_text(encoding="utf-8")
        return json.loads(content) if name.endswith(".json") else content


def assert_complete(run, thread_id):
    brief = run.report(thread_id, "brief.json")
    assert list(brief) == SECTIONS
    markdown = run.report(thread_id, "brief.md")
    assert [line for line in markdown.splitlines() if line.startswith("## ")] == HEADINGS
    return brief


def path_taken(graph, thread_id):
    history = list(graph.get_state_history({"configurable": {"thread_id": thread_id}}))
    return [node for snapshot in reversed(history) for node in snapshot.next if node != "__start__"]


# ── clear + ambiguous, through the CLI ───────────────────────────────────────
def test_clear_request_writes_both_reports_without_asking(tmp_path):
    run = Run(tmp_path, FakeLLM([CLEAR]), FakeAdzuna({("data analyst", 1): rows(12)}, count=640))

    assert run(CLEAR_TEXT, "--thread-id", "clear") == 0
    assert run.asked == []
    brief = assert_complete(run, "clear")
    assert brief["insights"]
    assert "## Summary" in run.text and "live Adzuna calls: 1" in run.text


def test_ambiguous_request_is_answered_interactively_on_one_thread(tmp_path):
    http = FakeAdzuna({("software engineer", 1): rows(4, title="Software Engineer", place="Texas")})
    run = Run(tmp_path, FakeLLM(AMBIGUOUS), http, replies=["Software engineer"])

    assert run("Engineer, Texas", "--thread-id", "amb") == 0
    assert len(run.asked) == 1 and "broad" in run.text
    assert_complete(run, "amb")
    assert run.report("amb", "evidence.json")["thread_id"] == "amb"
    assert {c["where"] for c in http.calls} == {"Texas"}


def test_answers_can_be_given_as_arguments_and_the_request_typed_at_a_prompt(tmp_path):
    http = FakeAdzuna({("software engineer", 1): rows(4, title="Software Engineer", place="Texas")})
    run = Run(tmp_path, FakeLLM(AMBIGUOUS), http, replies=["Engineer, Texas"])

    assert run("--answer", "Software engineer", "--thread-id", "a2") == 0
    assert run.asked == ["Hiring request: "]


def test_insufficient_answers_still_produce_a_complete_honest_report(tmp_path):
    run = Run(tmp_path, FakeLLM([{"role": "Data Analyst"}]), FakeAdzuna({}),
              replies=["not sure", "anywhere"])

    assert run("I need a data analyst", "--thread-id", "vague") == 0
    brief = assert_complete(run, "vague")
    assert brief["hiring_outlook"]["label"] is None
    assert run.http.calls == []


def test_cancelling_at_a_question_writes_nothing(tmp_path):
    run = Run(tmp_path, FakeLLM([{"role": "Data Analyst"}]), FakeAdzuna({}))

    assert run("I need a data analyst", "--thread-id", "gone") == 1
    assert "Cancelled" in run.text
    assert not run.out_dir.exists()


@pytest.mark.parametrize("argv", [["x", "--thread-id", "../escape"], ["   "]])
def test_unusable_arguments_are_refused(tmp_path, argv):
    run = Run(tmp_path, FakeLLM([CLEAR]), FakeAdzuna({}))

    assert run(*argv) == 2
    assert not run.out_dir.exists()


def test_cached_only_never_calls_adzuna(tmp_path):
    first = Run(tmp_path, FakeLLM([CLEAR]), FakeAdzuna({("data analyst", 1): rows(3)}))
    first(CLEAR_TEXT, "--thread-id", "fill")
    offline = Run(tmp_path, FakeLLM([CLEAR]), FakeAdzuna({}))

    assert offline(CLEAR_TEXT, "--thread-id", "off", "--cached-only") == 0
    assert offline.http.calls == []
    assert offline.report("off", "evidence.json")["analysis"]["unique_postings_analysed"] == 3


def test_unexpected_failure_is_reported_without_its_message(tmp_path):
    run = Run(tmp_path, FakeLLM([CLEAR]), FakeAdzuna({}))
    run.make_graph = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("app_key=SECRET"))

    assert run(CLEAR_TEXT) == 1
    assert "RuntimeError" in run.text and "SECRET" not in run.text


# ── routing, budgets, failures ───────────────────────────────────────────────
def test_both_routing_decisions_take_both_branches(tmp_path):
    run = Run(tmp_path, FakeLLM([CLEAR]), FakeAdzuna({("data analyst", 1): rows(3)}))
    graph = run.make_graph()
    start(graph, CLEAR_TEXT, "straight")
    assert path_taken(graph, "straight") == [
        "intake", "plan_search", "fetch_postings", "analyse", "write_brief"]

    run = Run(tmp_path / "b", FakeLLM(AMBIGUOUS, variants=["Software Developer"]), FakeAdzuna({}))
    graph = run.make_graph()
    start(graph, "Engineer, Texas", "loop")
    resume(graph, "Software engineer", "loop")
    assert path_taken(graph, "loop") == [
        "intake", "clarify", "revalidate", "plan_search",
        "fetch_postings", "broaden", "fetch_postings", "broaden", "fetch_postings",
        "analyse", "write_brief"]


def test_broadening_never_exceeds_two_even_if_configured_higher(tmp_path):
    llm = FakeLLM([CLEAR], variants=[f"Data {w} Analyst" for w in ("Analytics", "Ops", "BI")])
    run = Run(tmp_path, llm, FakeAdzuna({}, count=500), floor_postings=99, max_broaden=50)
    graph = run.make_graph()
    state = start(graph, CLEAR_TEXT, "t")

    assert state["retry_count"] == 2
    assert path_taken(graph, "t").count("broaden") == 2


@pytest.mark.parametrize("limit", range(0, 9))
def test_llm_budget_holds_at_every_limit(tmp_path, limit):
    llm = FakeLLM(AMBIGUOUS, variants=["Software Developer"])
    http = FakeAdzuna({("software engineer", 1): rows(40, title="Software Engineer", place="Texas")})
    run = Run(tmp_path, llm, http, max_llm_calls=limit, skill_batch_size=10, floor_postings=99)
    graph = run.make_graph()
    state = start(graph, "Engineer, Texas", "t")
    while pending_questions(state):
        state = resume(graph, "Software engineer in Texas", "t")

    assert len(llm.calls) <= limit
    assert state["llm_calls_made"] <= limit
    assert state["brief"]


def test_model_clients_do_not_retry_behind_the_budget(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_dummy_for_construction")

    assert make_llm(Config()).max_retries == 0


@pytest.mark.parametrize("limit", [0, 1, 3])
def test_adzuna_budget_includes_retries(tmp_path, limit):
    http = FakeAdzuna({}, status=500)
    llm = FakeLLM([CLEAR], variants=["Data Analytics Analyst", "Data Ops Analyst"])
    run = Run(tmp_path, llm, http, max_api_calls=limit)

    assert run(CLEAR_TEXT, "--thread-id", "t") == 0
    assert len(http.calls) <= limit
    brief = assert_complete(run, "t")
    assert brief["recommendations"]["salary_band"] is None


def test_network_failure_gives_a_report_that_says_so(tmp_path):
    def down(url, params=None, timeout=None):
        raise requests.ConnectionError("app_key=key")

    run = Run(tmp_path, FakeLLM([CLEAR]), down)

    assert run(CLEAR_TEXT, "--thread-id", "net") == 0
    brief = assert_complete(run, "net")
    assert any("network_error" in note for note in brief["run_notes"])
    assert "app_key" not in run.text + json.dumps(brief)


def test_postings_with_no_salary_date_or_company_do_not_crash(tmp_path):
    bare = [{"id": str(i), "title": "Data Analyst", "created": "2026-12-01T00:00:00Z",
             "location": {"display_name": "Bangalore", "area": ["India", "Bangalore"]}}
            for i in range(3)]
    run = Run(tmp_path, FakeLLM([CLEAR]), FakeAdzuna({("data analyst", 1): bare}))

    assert run(CLEAR_TEXT, "--thread-id", "bare") == 0
    brief = assert_complete(run, "bare")
    assert brief["recommendations"]["salary_band"] is None
    assert any("Salary not available" in n for n in brief["run_notes"])


# ── geography ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "request_text,model_location,expected",
    [
        ("Hire a data analyst in Austin, Texas", "Texas", "Austin, Texas"),
        ("Data analyst in Koramangala, Bangalore, India", "India", "Koramangala, Bangalore, India"),
        ("Hire a Data Analyst in Bangalore", "Bangalore", "Bangalore"),
        ("Data analyst, Texas", "Texas", "Texas"),
    ],
)
def test_the_model_cannot_drop_the_narrower_part_of_a_location(
        tmp_path, request_text, model_location, expected):
    country = "us" if "Texas" in expected else "in"
    llm = FakeLLM([{"role": "Data Analyst", "location": model_location, "country": country}])
    state = start(Run(tmp_path, llm, FakeAdzuna({})).make_graph(), request_text, "geo")

    assert state["parsed"].location == expected


# ── numbers come from the evidence ───────────────────────────────────────────
def test_each_figure_is_attached_to_the_right_claim(tmp_path):
    postings = [raw(i) for i in range(1, 13)] + [raw(13, salary_is_predicted="1")]
    run = Run(tmp_path, FakeLLM([CLEAR]), FakeAdzuna({("data analyst", 1): postings}, count=640))
    run(CLEAR_TEXT, "--thread-id", "n")
    brief, evidence = run.report("n", "brief.json"), run.report("n", "evidence.json")

    kept = evidence["postings"]
    paid = [p for p in kept if not p["salary_is_predicted"]]
    pay = [p["salary_min"] for p in paid]
    p25, _, p75 = quantiles(pay, n=4, method="inclusive")
    share = round(100 * len(pay) / len(kept))
    salary = (f"Median disclosed salary is INR {median(pay):,.0f} per year (middle half INR "
              f"{p25:,.0f} to INR {p75:,.0f}), from {len(pay)} of {len(kept)} postings "
              f"({share}% disclose pay). Salary concentration: Acme supplies 6 of these 12, from "
              "2 employers in total.")
    ids = sorted(p["id"] for p in kept)
    expected = [
        (f"{len(kept)} unique postings matched the role and location.", ids),
        (salary, sorted(p["id"] for p in paid)),
        ("Most named skills: python (13 of 13), sql (13 of 13).", ids),
        ("Most frequent employers: Acme (7), Beta (6).", ids),
        (f"Median posting age is {NOW.day - 1} days.", ids),
    ]

    assert [(i["text"], i["evidence_ids"]) for i in brief["insights"]] == expected
    assert [i["n_postings"] for i in brief["insights"]] == [len(e) for _, e in expected]
    assert brief["summary"].startswith(
        f"13 unique postings matched 'Data Analyst' in Bangalore, posted within the last 30 days. "
        f"{salary} Demand-side hiring outlook: Competitive.")
    assert brief["recommendations"]["salary_band"] == (
        f"INR {p25:,.0f} to INR {p75:,.0f} per year (disclosed salaries, n=12, Low confidence)")
    assert brief["hiring_outlook"]["reason"] == (
        "640 search matches for 'Data Analyst (last 30 days)' (not market size); median age of "
        "13 analysed postings is 10 days.")
    assert evidence["analysis"]["skill_evidence"] == {"python": ids, "sql": ids}


@pytest.mark.parametrize(
    "summary",
    ["There are hundreds of openings.", "Demand has doubled.", "Dozens of firms are hiring.",
     "The majority of postings disclose pay.", "Thousands of roles are open."],
)
def test_vague_quantities_in_the_summary_are_replaced(tmp_path, summary):
    run = Run(tmp_path, FakeLLM([CLEAR], summary=summary),
              FakeAdzuna({("data analyst", 1): rows(3)}))
    run(CLEAR_TEXT, "--thread-id", "v")

    assert run.report("v", "brief.json")["summary"] != summary


# ── rate limits ──────────────────────────────────────────────────────────────
class Limited(Exception):
    status_code = 429
    response = None


def test_rate_limited_tool_call_is_retried_and_counted(tmp_path):
    class Flaky(FakeLLM):
        failed = False

        def bind_tools(self, tools):
            bound = super().bind_tools(tools)
            llm = self

            class Once:
                def invoke(self, messages):
                    if not llm.failed:
                        llm.failed = True
                        llm.calls.append("tool")
                        raise Limited
                    return bound.invoke(messages)

            return Once()

    llm = Flaky([CLEAR], tool_args={"what": "Data Analyst", "where": "Bangalore", "country": "in"})
    run = Run(tmp_path, llm, FakeAdzuna({("data analyst", 1): rows(3)}))
    waits = []
    graph = run.make_graph(sleep=waits.append)
    state = start(graph, CLEAR_TEXT, "t")

    assert waits == [10.0]
    assert llm.calls.count("tool") == 2
    assert state["llm_calls_made"] == len(llm.calls)
    assert any("chosen by the model" in n for n in state["brief"].run_notes)
