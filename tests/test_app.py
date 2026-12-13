"""The Streamlit app, driven headlessly. No network, no quota."""

import html
from concurrent.futures import ThreadPoolExecutor

import pytest
from streamlit.testing.v1 import AppTest

from scout.config import Config
from scout.ui import live
from test_cli import Run
from test_graph import CLEAR, CLEAR_TEXT, FakeAdzuna, FakeLLM, raw, rows

KEYS = ("GROQ_API_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY")
BROAD = {"role": "Engineer", "location": "Texas", "country": "us"}
SOFTWARE = {"role": "Software Engineer", "location": "Texas", "country": "us"}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ("SCOUT_APP_MAX_RUNS", "SCOUT_MAX_API_CALLS", *KEYS):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SCOUT_APP_SKIP_DOTENV", "1")
    live.reset_run_count()


def app():
    return AppTest.from_file("../app.py", default_timeout=60).run()


def text(at):
    parts = [m.value for m in at.markdown]
    parts += [e.value for kind in (at.info, at.warning, at.error, at.success) for e in kind]
    return html.unescape(" ".join(parts))


def button(at, label):
    return next(b for b in at.button if label in b.label)


def say(at, key, message):
    at.chat_input(key=key).set_value(message).run()
    return at


def software_jobs():
    return FakeAdzuna({("software engineer", 1): [raw(i, "Software Engineer", "Texas")
                                                  for i in range(1, 5)]})


def configure(monkeypatch):
    for key in KEYS:
        monkeypatch.setenv(key, "test-value")


def live_app(monkeypatch, tmp_path, llm, http, **config):
    configure(monkeypatch)
    runner = Run(tmp_path, llm, http, **config)
    monkeypatch.setattr(live, "make_graph", runner.make_graph)
    return app()


# ── the landing page ─────────────────────────────────────────────────────────
def test_the_app_opens_straight_to_research(monkeypatch, tmp_path):
    llm, http = FakeLLM([CLEAR]), FakeAdzuna({})
    at = live_app(monkeypatch, tmp_path, llm, http)
    page = text(at)

    assert not at.exception
    assert "Who are you hiring?" in page
    assert len(at.chat_input) == 1 and not at.chat_input[0].disabled
    assert not at.radio and not at.text_input
    assert {b.key for b in at.button} == {"example_analyst", "example_engineer"}
    for gone in ("Demo", "Recorded", "Live research", "password", "quota"):
        assert gone.lower() not in page.lower()
    assert llm.calls == [] and http.calls == []


def test_without_keys_research_is_unavailable_and_nothing_is_substituted(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("external call attempted")

    monkeypatch.setattr(live, "make_graph", refuse)
    at = app()
    page = text(at)

    assert not at.exception
    assert "Research is unavailable" in page
    assert at.chat_input[0].disabled and all(b.disabled for b in at.button)
    assert "Median disclosed salary" not in page and "API_KEY" not in page


# ── live research ────────────────────────────────────────────────────────────
def test_an_arbitrary_request_runs_the_graph_exactly_once(monkeypatch, tmp_path):
    llm = FakeLLM([{"role": "Nurse", "location": "London", "country": "gb"}])
    http = FakeAdzuna({("nurse", 1): [raw(i, "Staff Nurse", "Bangalore") for i in (1, 2)]})
    at = live_app(monkeypatch, tmp_path, llm, http)
    say(at, "request", "We need a nurse in London,\nideally experienced.")

    assert not at.exception
    assert llm.calls.count("ParsedRequest") == 1 and http.calls
    calls = (len(llm.calls), len(http.calls))
    for _ in range(3):
        at.run()

    assert (len(llm.calls), len(http.calls)) == calls
    assert "Recorded run" not in text(at)


def test_the_report_is_headed_with_what_was_researched(monkeypatch, tmp_path):
    http = FakeAdzuna({("data analyst", 1): rows(5)})
    at = live_app(monkeypatch, tmp_path, FakeLLM([CLEAR]), http)
    say(at, "request", CLEAR_TEXT)
    page = text(at)

    assert "Data Analyst — Bangalore, India" in page
    assert "₹300" in page and "INR " not in page
    assert "Median disclosed salary" in page and len(at.get("download_button")) == 3
    for section in ("summary", "insights", "recommendations", "hiring-outlook", "run-notes"):
        assert f'href="#{section}"' in page and f'id="{section}"' in page


def test_an_example_card_starts_genuine_research(monkeypatch, tmp_path):
    llm, http = FakeLLM([BROAD]), FakeAdzuna({})
    at = live_app(monkeypatch, tmp_path, llm, http)

    at.button(key="example_engineer").click().run()

    assert llm.calls == ["ParsedRequest"] and "is broad" in text(at)


def test_free_text_answers_resume_the_same_thread(monkeypatch, tmp_path):
    llm, http = FakeLLM([BROAD, SOFTWARE]), software_jobs()
    at = live_app(monkeypatch, tmp_path, llm, http)
    say(at, "request", "We need to hire an Engineer in Texas")
    assert "is broad" in text(at) and http.calls == []
    assert 'data-stage="clarify" data-state="waiting"' in " ".join(m.value for m in at.markdown)
    thread = at.session_state["live"]["thread_id"]
    at.run()
    assert llm.calls.count("ParsedRequest") == 1

    say(at, "answer", "Software Engineer, backend please")

    assert at.session_state["live"]["thread_id"] == thread
    assert "Median disclosed salary" in text(at)
    assert "Software Engineer — Texas, United States" in text(at)
    assert "We need to hire an Engineer in Texas" in text(at)  # original request is kept
    assert "Software Engineer, backend please" in text(at)
    assert llm.calls.count("ParsedRequest") == 2 and len(http.calls) >= 1


def test_multiple_clarification_rounds_keep_the_whole_conversation(monkeypatch, tmp_path):
    llm, http = FakeLLM([BROAD, BROAD, SOFTWARE]), software_jobs()
    at = live_app(monkeypatch, tmp_path, llm, http)
    say(at, "request", "We need to hire an Engineer in Texas")

    say(at, "answer", "an engineer")
    assert "Median disclosed salary" not in text(at) and "an engineer" in text(at)
    say(at, "answer", "Software Engineer")

    page = text(at)
    assert "Median disclosed salary" in page
    assert "an engineer" in page and page.count("is broad") >= 2


def test_a_vague_answer_is_not_sent_to_the_agent(monkeypatch, tmp_path):
    llm, http = FakeLLM([BROAD, SOFTWARE]), software_jobs()
    at = live_app(monkeypatch, tmp_path, llm, http)
    say(at, "request", "We need to hire an Engineer in Texas")

    say(at, "answer", "not sure")

    assert "does not narrow" in text(at) and llm.calls.count("ParsedRequest") == 1
    assert len(at.chat_input) == 1


def test_a_suggestion_fills_the_composer_without_sending(monkeypatch, tmp_path):
    llm, http = FakeLLM([BROAD, SOFTWARE]), software_jobs()
    at = live_app(monkeypatch, tmp_path, llm, http)
    say(at, "request", "We need to hire an Engineer in Texas")

    at.button(key="chip_0").click().run()

    assert at.chat_input(key="answer").proto.value == "Software Engineer"
    assert llm.calls.count("ParsedRequest") == 1


def test_new_research_starts_a_fresh_thread(monkeypatch, tmp_path):
    llm, http = FakeLLM([CLEAR]), FakeAdzuna({("data analyst", 1): rows(5)})
    at = live_app(monkeypatch, tmp_path, llm, http)
    say(at, "request", CLEAR_TEXT)
    first = at.session_state["live"]["thread_id"]

    button(at, "New research").click().run()
    assert "live" not in at.session_state
    say(at, "request", CLEAR_TEXT)

    assert at.session_state["live"]["thread_id"] != first


def test_the_run_limit_stops_further_research(monkeypatch, tmp_path):
    monkeypatch.setenv("SCOUT_APP_MAX_RUNS", "1")
    llm, http = FakeLLM([CLEAR]), FakeAdzuna({("data analyst", 1): rows(3)})
    at = live_app(monkeypatch, tmp_path, llm, http)
    say(at, "request", CLEAR_TEXT)
    button(at, "New research").click().run()
    calls = len(llm.calls)

    say(at, "request", CLEAR_TEXT)

    assert "research limit" in text(at) and len(llm.calls) == calls


def test_the_run_limit_holds_under_concurrency():
    with ThreadPoolExecutor(16) as pool:
        granted = list(pool.map(lambda _: live.take_run(5), range(200)))

    assert granted.count(True) == 5


def test_sessions_share_one_adzuna_budget(monkeypatch, tmp_path):
    http = FakeAdzuna({("data analyst", 1): rows(5), ("nurse", 1): rows(5, title="Nurse")})
    llm = FakeLLM([CLEAR, {"role": "Nurse", "location": "Bangalore", "country": "in"}])
    configure(monkeypatch)
    runner = Run(tmp_path, llm, http, max_total_api_calls=1, max_broaden=0)
    monkeypatch.setattr(live, "make_graph", runner.make_graph)

    say(app(), "request", CLEAR_TEXT)
    second = say(app(), "request", "Hire a Nurse in Bangalore")

    assert len(http.calls) == 1
    assert "lifetime limit" in text(second) and "Not available" in text(second)


def test_an_unavailable_language_model_is_said_plainly(monkeypatch, tmp_path):
    class Down(FakeLLM):
        def with_structured_output(self, schema):
            raise RuntimeError("boom")

    at = live_app(monkeypatch, tmp_path, Down([CLEAR]), FakeAdzuna({}))
    say(at, "request", CLEAR_TEXT)

    assert not at.exception
    assert "language model is unavailable" in text(at)


@pytest.mark.parametrize("environment,expected", [(None, 3), ("2", 2), ("20", 3)])
def test_a_web_run_is_capped_at_three_adzuna_calls(monkeypatch, environment, expected):
    if environment:
        monkeypatch.setenv("SCOUT_MAX_API_CALLS", environment)
    seen = []
    monkeypatch.setattr(live, "make_graph", lambda config: seen.append(config))

    live.new_graph()

    assert seen[0].max_api_calls == expected and isinstance(seen[0], Config)


# ── failures ─────────────────────────────────────────────────────────────────
def test_a_crash_shows_a_safe_message(monkeypatch, tmp_path):
    at = live_app(monkeypatch, tmp_path, FakeLLM([CLEAR]), FakeAdzuna({}))

    def boom(*args, **kwargs):
        raise RuntimeError("https://api.example/?app_key=SECRET123")

    monkeypatch.setattr(live, "make_graph", boom)
    say(at, "request", CLEAR_TEXT)

    assert not at.exception
    assert "RuntimeError" in text(at) and "SECRET123" not in text(at)


@pytest.mark.parametrize(
    "http,config,words",
    [(FakeAdzuna({}, status=429), {}, "quota is used up"),
     (FakeAdzuna({}), {"max_total_api_calls": 0}, "lifetime limit")],
)
def test_quota_problems_are_explained(
        monkeypatch, tmp_path, http, config, words):
    at = live_app(monkeypatch, tmp_path, FakeLLM([CLEAR]), http, **config)
    say(at, "request", CLEAR_TEXT)

    assert not at.exception
    assert words in text(at) and "Not available" in text(at)
    assert "Recorded" not in text(at)  # nothing is substituted


def test_hostile_posting_text_is_shown_as_text(monkeypatch, tmp_path):
    postings = [raw(i, company={"display_name": "<img src=x onerror=alert(1)>"}) for i in (1, 2)]
    at = live_app(monkeypatch, tmp_path, FakeLLM([CLEAR]),
                         FakeAdzuna({("data analyst", 1): postings}))
    say(at, "request", CLEAR_TEXT)

    assert not at.exception
    assert not any("<img" in m.value for m in at.markdown)


def test_every_screen_credits_the_adzuna_api(monkeypatch, tmp_path):
    http = FakeAdzuna({("data analyst", 1): rows(5)})
    at = live_app(monkeypatch, tmp_path, FakeLLM([CLEAR]), http)
    assert ">The Adzuna API</a>" in text(at)

    say(at, "request", CLEAR_TEXT)
    page = text(at)
    assert ">The Adzuna API</a>" in page
    assert 'class="adzuna-label"' in page  # on the listed postings themselves
