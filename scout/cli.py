"""
Command-line entry point.

    python -m scout.cli "Data Analyst in Bangalore"
    python -m scout.cli "Engineer, Texas" --cached-only

Asks the clarifying questions, resumes the same thread with the answers, prints
the Markdown brief and writes brief.json, brief.md and evidence.json.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sys
from functools import partial
from typing import Callable, Optional

from scout.config import Config
from scout.graph import build_graph, new_thread_id, pending_questions, resume, start
from scout.nodes.write import render_markdown
from scout.tools.adzuna import AdzunaClient

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m scout.cli", description="Talent market scout")
    parser.add_argument("request", nargs="?", help="hiring request; asked for if omitted")
    parser.add_argument("--answer", action="append", default=[],
                        help="answer to a clarifying question, in order (repeatable)")
    parser.add_argument("--thread-id", help="letters, digits, '-' or '_'; generated if omitted")
    parser.add_argument("--out", default="reports", help="report folder (default: reports)")
    parser.add_argument("--overwrite", action="store_true",
                        help="replace an existing report with the same thread id")
    parser.add_argument("--cached-only", action="store_true",
                        help="use cached job data only; never call Adzuna")
    return parser


def evidence_of(state: dict, thread_id: str) -> dict:
    """The evidence file's content (shared with the web UI)."""
    analysis = state.get("analysis")
    return {
        "thread_id": thread_id,
        "llm_calls_made": state.get("llm_calls_made", 0),
        "api_calls_made": state.get("api_calls_made", 0),
        "data_retrieved_at": state.get("retrieved_at", []),
        "analysis": analysis.model_dump(mode="json") if analysis else None,
        "postings": [p.model_dump(mode="json") for p in state.get("postings", [])],
    }


def _write_reports(folder: pathlib.Path, state: dict, thread_id: str, markdown: str) -> None:
    brief = state["brief"].model_dump(mode="json")
    evidence = evidence_of(state, thread_id)
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in [
        ("brief.json", json.dumps(brief, indent=2, ensure_ascii=False)),
        ("brief.md", markdown),
        ("evidence.json", json.dumps(evidence, indent=2, ensure_ascii=False)),
    ]:
        (folder / name).write_text(content, encoding="utf-8")


def main(
    argv: Optional[list[str]] = None, *,
    ask: Callable[[str], str] = input,
    out: Callable[..., None] = print,
    make_graph: Callable = build_graph,
) -> int:
    """Exit code 0: a brief was written. 1: cancelled or failed. 2: bad input."""
    args = _parser().parse_args(argv)
    thread_id = args.thread_id or new_thread_id()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", thread_id):
        out("Invalid --thread-id: use letters, digits, '-' or '_'.")
        return 2
    if (pathlib.Path(args.out) / thread_id / "brief.json").exists() and not args.overwrite:
        out(f"A report for thread '{thread_id}' exists. Use another --thread-id or --overwrite.")
        return 2
    try:
        request = (args.request if args.request is not None else ask("Hiring request: ")).strip()
        if not request:
            out("No hiring request given.")
            return 2

        overrides = {"make_provider": partial(AdzunaClient, offline=True)} if args.cached_only else {}
        graph = make_graph(Config.from_env(), **overrides)
        state = start(graph, request, thread_id)

        answers = list(args.answer)
        while questions := pending_questions(state):
            replies = []
            for question in questions:
                out(f"? {question}")
                if answers:
                    replies.append(answers.pop(0))
                    out(f"> {replies[-1]}")
                else:
                    replies.append(ask("> "))
            state = resume(graph, replies, thread_id)

        markdown = render_markdown(state["brief"], state.get("postings", []))
        folder = pathlib.Path(args.out) / thread_id
        _write_reports(folder, state, thread_id, markdown)
    except (KeyboardInterrupt, EOFError):
        out("Cancelled. No report was written.")
        return 1
    except Exception as error:  # message withheld: it may contain request URLs or keys
        out(f"Run failed: {type(error).__name__}. No report was written.")
        return 1

    out(markdown)
    out(f"Thread {thread_id} | LLM calls: {state.get('llm_calls_made', 0)} | "
        f"live Adzuna calls: {state.get('api_calls_made', 0)} | reports: {folder}")
    return 0


def _entry() -> int:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if not os.getenv("GROQ_API_KEY"):
        print("GROQ_API_KEY is not set. Copy .env.example to .env and add it.")
        return 2
    return main()


if __name__ == "__main__":
    sys.exit(_entry())
