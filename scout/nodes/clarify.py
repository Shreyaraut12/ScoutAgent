"""Human-in-the-loop: pause for answers, then validate them."""

from __future__ import annotations

from langgraph.types import interrupt

from scout.nodes.deps import Deps
from scout.nodes.intake import SYSTEM, ParsedRequest, accept, is_vague, role_is_broad
from scout.state import ScoutState


def clarify(state: ScoutState, deps: Deps) -> dict:
    questions = state["questions"]
    reply = interrupt({"questions": questions})  # nothing with side effects may precede this
    replies = [str(r).strip() for r in (reply if isinstance(reply, list) else [reply])]
    note = f"Asked: {' '.join(questions)} Answered: {' / '.join(replies) or '(blank)'}"
    return {
        "answers": state.get("answers", []) + replies,
        "clarify_rounds": state.get("clarify_rounds", 0) + 1,
        "run_notes": state.get("run_notes", []) + [note],
    }


def revalidate(state: ScoutState, deps: Deps) -> dict:
    """Re-check with the answers. Vague answers add nothing."""
    answers = [a for a in state.get("answers", []) if not is_vague(a)]
    previous = state["parsed"]
    notes = list(state.get("run_notes", []))
    used = state.get("llm_calls_made", 0)
    texts = [*reversed(answers), state["raw_request"]]

    parsed = None
    if answers:
        prompt = (
            f"Request: {state['raw_request']}\nQuestions asked: {' '.join(state['questions'])}\n"
            f"The user's answers (they override the request): {' / '.join(answers)}"
        )
        parsed, used = deps.structured(ParsedRequest, [("system", SYSTEM), ("human", prompt)], used)
        if parsed is None:
            notes.append("The language model was unavailable while reading the answers.")

    known = previous.model_dump(include={"role", "location", "country", "seniority", "remote"})
    if parsed is not None:
        known.update({k: v for k, v in parsed.model_dump().items() if v is not None and v != ""})
    query, questions = accept(ParsedRequest(**known), texts)

    exhausted = state.get("clarify_rounds", 0) > deps.config.max_clarify_rounds
    spent = used >= deps.config.max_llm_calls and bool(questions)
    unresolved = spent or (exhausted and bool(query.missing_essentials()))
    if exhausted and not unresolved:
        if query.role and role_is_broad(query.role):
            notes.append(f"The role '{query.role}' is still broad; results may mix different jobs.")
        questions = []

    return {
        "parsed": query, "questions": questions, "needs_clarification": bool(questions),
        "unresolved": unresolved, "llm_calls_made": used, "run_notes": notes,
    }
