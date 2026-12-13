"""
Drive the existing LangGraph from the UI: stream one segment at a time (until it
pauses or finishes) so progress can be shown. One graph object per browser
session keeps the MemorySaver checkpoint the resume needs.
"""

from __future__ import annotations

import threading
from dataclasses import replace
from typing import Callable, Optional

from langgraph.types import Command

from scout.config import Config
from scout.graph import build_graph

make_graph = build_graph  # tests replace this

MAX_API_CALLS_PER_RUN = 3

_runs = 0
_lock = threading.Lock()


def take_run(limit: int) -> bool:
    """Count one live run for this server process; False once the limit is reached."""
    global _runs
    with _lock:
        if _runs >= limit:
            return False
        _runs += 1
        return True


def reset_run_count() -> None:
    global _runs
    with _lock:
        _runs = 0


def new_graph():
    config = Config.from_env()
    return make_graph(replace(config, max_api_calls=min(config.max_api_calls,
                                                        MAX_API_CALLS_PER_RUN)))


def run_segment(graph, thread_id: str, payload: dict,
                on_node: Callable[[str, Optional[dict]], None]):
    """`payload` is {"request": text} or {"answers": [...]}.

    `on_node(name, None)` is called as each node starts and `on_node(name,
    update)` when it finishes. Returns (pending questions, final state)."""
    config = {"configurable": {"thread_id": thread_id}}
    step = ({"raw_request": payload["request"]} if "request" in payload
            else Command(resume=payload["answers"]))
    questions: list[str] = []
    for mode, data in graph.stream(step, config, stream_mode=["tasks", "updates"]):
        if mode == "updates":
            if "__interrupt__" in data:
                questions = list(data["__interrupt__"][0].value["questions"])
        elif "input" in data:
            on_node(data["name"], None)
        elif not data.get("error") and not data.get("interrupts"):
            on_node(data["name"], dict(data.get("result") or {}))
    return questions, graph.get_state(config).values
