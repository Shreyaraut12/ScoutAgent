"""
ScoutAgent web app:  streamlit run app.py

Type a hiring request and the agent researches it, asking in a chat when
something is unclear. Provider keys come from .env or Streamlit secrets.
"""

from __future__ import annotations

import os
import pathlib

import streamlit as st

from scout.graph import new_thread_id
from scout.nodes.intake import is_vague
from scout.ui import live, theme, views
from scout.ui.progress import STARTING, Progress
from scout.ui.report import EXAMPLES, MODEL_DOWN, live_report, suggestions, tidy_answer
from scout.ui.settings import load_settings

ROOT = pathlib.Path(__file__).resolve().parent
PITCH = ("Talent-market briefs from real job postings: demand, pay and skills, "
         "with the evidence behind every figure.")


def load_environment() -> None:
    """Server-side configuration only: .env for local use, Streamlit secrets when hosted."""
    if not os.getenv("SCOUT_APP_SKIP_DOTENV"):
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env")
    try:
        for name, value in st.secrets.items():
            if isinstance(value, (str, int, bool)):
                os.environ.setdefault(name, str(value))
    except FileNotFoundError:  # no secrets file: configuration is in the environment
        pass


# ── state changes (callbacks, so each happens once per click) ────────────────
def reset() -> None:
    for key in ("live", "answer", "notice", "request"):
        st.session_state.pop(key, None)


def start_research(max_runs: int, example: str | None = None) -> None:
    text = (example or st.session_state.get("request") or "").strip()
    if not text or st.session_state.get("live"):
        return
    if not live.take_run(max_runs):
        st.session_state.notice = (
            "This server has reached its research limit. Please try again later.")
        return
    st.session_state.notice = None
    st.session_state.live = {
        "graph": None, "thread_id": new_thread_id(), "request": text,
        "pending": {"request": text}, "running": False, "questions": [],
        "transcript": [("you", text)], "progress": Progress(), "report": None, "error": None,
        "model_down": False,
    }


def send_answer() -> None:
    run = st.session_state.get("live")
    text = (st.session_state.get("answer") or "").strip()
    if not run or run["pending"] or not text:
        return
    if is_vague(tidy_answer(text)):
        st.session_state.notice = (
            "That does not narrow it down. Name a specific job title, place or date range, "
            "or start a new research.")
        return
    st.session_state.notice = None
    run["transcript"].append(("you", text))
    run["pending"] = {"answers": [tidy_answer(text)]}


def suggest(text: str) -> None:
    st.session_state.answer = text


# ── screens ──────────────────────────────────────────────────────────────────
def show_notice() -> None:
    if st.session_state.get("notice"):
        st.info(st.session_state.notice)


def home(configured: bool, max_runs: int) -> None:
    theme.hero(PITCH)
    _, middle, _ = st.columns([1, 8, 1])
    with middle:
        st.chat_input("Describe the role and location, for example: Data Analyst in Bangalore",
                      key="request", max_chars=500, disabled=not configured,
                      on_submit=start_research, args=(max_runs,))
        if not configured:
            st.error("Research is unavailable right now: this server is not configured to reach "
                     "its data providers.")
        show_notice()
        for column, example in zip(st.columns(len(EXAMPLES)), EXAMPLES):
            column.button(f"**{example.title}**  \n{example.blurb}", key=f"example_{example.key}",
                          icon=example.icon, width="stretch", disabled=not configured,
                          on_click=start_research, args=(max_runs, example.request))


def _failure(error: Exception) -> str:
    """A message safe to show: the exception text may hold request URLs or keys."""
    kind = type(error).__name__
    if "RateLimit" in kind:
        what = "The language model's rate limit was reached. Please wait a minute."
    elif "Timeout" in kind or "Connection" in kind:
        what = "A data provider could not be reached in time."
    else:
        what = "Please try again in a few minutes."
    return f"The research could not be completed ({kind}). {what}"


def _progress_message(node: str, update: dict | None) -> str | None:
    if update is None:
        return STARTING.get(node)
    if node == "fetch_postings" and "postings" in update:
        return f"{len(update['postings'])} relevant postings so far"
    if node == "broaden" and update.get("run_notes"):
        return update["run_notes"][-1]
    if node == "analyse" and "analysis" in update:
        found = update["analysis"]
        return (f"Skills read from {found.skills_analysed} of "
                f"{found.unique_postings_analysed} postings")
    return None


def execute(run: dict) -> None:
    """Run one graph segment. No inputs are on screen meanwhile, and the job is
    taken off the queue first, so a rerun can never repeat its API calls."""
    job, run["pending"], run["running"] = run["pending"], None, True
    progress = run["progress"]
    indicator = st.empty()
    views.conversation(run["transcript"])
    with st.status("Researching", expanded=True) as status:
        def on_node(node: str, update: dict | None) -> None:
            if update is None:
                progress.start(node)
                theme.workflow(progress, into=indicator)
            message = _progress_message(node, update)
            if message:
                status.write(theme.esc(message))

        try:
            run["graph"] = run["graph"] or live.new_graph()
            questions, state = live.run_segment(run["graph"], run["thread_id"], job, on_node)
            run["questions"] = questions
            run["transcript"] += [("agent", q) for q in questions]
            run["model_down"] = any(n.startswith(MODEL_DOWN) for n in state.get("run_notes", []))
            if questions:
                progress.wait()
            else:
                progress.finish()
                run["report"] = live_report(state, run["thread_id"], run["request"],
                                            run["transcript"])
        except Exception as error:
            run["error"] = _failure(error)
    run["running"] = False
    st.rerun()


def clarify_screen(run: dict) -> None:
    theme.workflow(run["progress"])
    _, middle, _ = st.columns([1, 8, 1])
    with middle:
        views.conversation(run["transcript"])
        if run["model_down"]:
            st.warning("The language model is unavailable right now, so your request may not "
                       "have been understood. You can answer below or try again shortly.")
        for i, (column, text) in enumerate(zip(st.columns(4), suggestions(run["questions"]))):
            column.button(text, key=f"chip_{i}", on_click=suggest, args=(text,), width="stretch")
        st.chat_input("Type your answer in your own words", key="answer", max_chars=300,
                      on_submit=send_answer)
        show_notice()


def screen(configured: bool, max_runs: int) -> None:
    run = st.session_state.get("live")
    if not run:
        home(configured, max_runs)
    elif run["pending"]:
        execute(run)
    elif run["report"]:
        views.dashboard(run["report"])
    elif run["error"]:
        views.conversation(run["transcript"])
        st.error(run["error"])
    elif run["running"]:
        st.warning("The last run was interrupted and was not retried. Start a new research.")
    else:
        clarify_screen(run)


def main() -> None:
    st.set_page_config(page_title="ScoutAgent", page_icon=":material/radar:", layout="wide",
                       initial_sidebar_state="collapsed")
    load_environment()
    settings = load_settings(os.environ)
    theme.inject()

    left, right = st.columns([7, 2], vertical_alignment="center")
    with left:
        theme.html(theme.brand())
    run = st.session_state.get("live")
    if run and not run["pending"]:
        with right:
            st.button("New research", key="new_research", on_click=reset, width="stretch")

    screen(settings.configured, settings.max_runs)
    theme.attribution()


main()
