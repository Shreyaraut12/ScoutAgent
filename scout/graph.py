"""
The StateGraph (DESIGN §2) and the thread-aware entry points.

    start(graph, request, thread_id)   -> state; paused if pending_questions(state)
    resume(graph, answers, thread_id)  -> state
"""

from __future__ import annotations

import uuid
from functools import partial
from typing import Optional

from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from scout import state as models
from scout.config import Config
from scout.nodes.analyse import analyse
from scout.nodes.broaden import broaden, next_broader_query
from scout.nodes.clarify import clarify, revalidate
from scout.nodes.deps import Deps
from scout.nodes.fetch import fetch_postings
from scout.nodes.intake import intake
from scout.nodes.plan import plan_search
from scout.nodes.write import stop_gracefully, write_brief
from scout.state import ScoutState

# Our own types the checkpointer may rebuild; anything else is not deserialized.
_CHECKPOINTED = (
    "Confidence", "Outlook", "RoleQuery", "SearchPlan", "Posting", "LabeledCount",
    "SalaryStats", "Insight", "Recommendation", "HiringOutlook", "Analysis", "MarketBrief",
)


def route_clarify(state: ScoutState) -> str:
    return "clarify" if state["needs_clarification"] else "plan_search"


def route_revalidated(state: ScoutState) -> str:
    if state.get("unresolved"):
        return "stop_gracefully"
    return route_clarify(state)


def route_enough(state: ScoutState, settings: Config) -> str:
    # not named `config`: LangGraph would treat that as its RunnableConfig
    enough = len(state.get("postings", [])) >= settings.floor_postings
    if not enough and next_broader_query(state, settings):
        return "broaden"
    return "analyse"


def build_graph(config: Optional[Config] = None, **dependencies):
    """`dependencies` override Deps fields: make_llm, make_provider, now."""
    deps = Deps(config=config or Config.from_env(), **dependencies)
    builder = StateGraph(ScoutState)
    for name, node in [
        ("intake", intake), ("clarify", clarify), ("revalidate", revalidate),
        ("plan_search", plan_search), ("fetch_postings", fetch_postings), ("broaden", broaden),
        ("analyse", analyse), ("write_brief", write_brief), ("stop_gracefully", stop_gracefully),
    ]:
        builder.add_node(name, partial(node, deps=deps))

    builder.add_edge(START, "intake")
    builder.add_conditional_edges("intake", route_clarify, ["clarify", "plan_search"])
    builder.add_edge("clarify", "revalidate")
    builder.add_conditional_edges(
        "revalidate", route_revalidated, ["clarify", "plan_search", "stop_gracefully"]
    )
    builder.add_edge("plan_search", "fetch_postings")
    builder.add_conditional_edges(
        "fetch_postings", partial(route_enough, settings=deps.config), ["broaden", "analyse"]
    )
    builder.add_edge("broaden", "fetch_postings")
    builder.add_edge("analyse", "write_brief")
    builder.add_edge("write_brief", END)
    builder.add_edge("stop_gracefully", END)

    serde = JsonPlusSerializer(
        allowed_msgpack_modules=[(models.__name__, name) for name in _CHECKPOINTED]
    )
    return builder.compile(checkpointer=MemorySaver(serde=serde))


def new_thread_id() -> str:
    return uuid.uuid4().hex


def _thread(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


def start(graph, request: str, thread_id: str) -> dict:
    if graph.get_state(_thread(thread_id)).values:
        raise ValueError(f"thread '{thread_id}' already has a request; use a new thread id")
    return graph.invoke({"raw_request": request}, _thread(thread_id))


def resume(graph, answers: str | list[str], thread_id: str) -> dict:
    if "clarify" not in graph.get_state(_thread(thread_id)).next:
        raise ValueError(f"thread '{thread_id}' is not waiting for an answer")
    return graph.invoke(Command(resume=answers), _thread(thread_id))


def pending_questions(state: dict) -> list[str]:
    interrupts = state.get("__interrupt__")
    return list(interrupts[0].value["questions"]) if interrupts else []
