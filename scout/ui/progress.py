"""
The five-step workflow indicator. Runs feed it the graph nodes as they
start; a finished run is read back from the report's run notes.
Nothing is timed or guessed.
"""

from __future__ import annotations

from dataclasses import dataclass

STAGES = (("understand", "Understand"), ("clarify", "Clarify"), ("search", "Search"),
          ("analyse", "Analyse"), ("brief", "Generate brief"))

NODE_STAGE = {
    "intake": "understand", "clarify": "clarify", "revalidate": "clarify",
    "plan_search": "search", "fetch_postings": "search", "broaden": "search",
    "analyse": "analyse", "write_brief": "brief", "stop_gracefully": "brief",
}

# what the node is doing, shown while it runs
STARTING = {
    "intake": "Reading your request",
    "clarify": "Reading your answer",
    "revalidate": "Checking what is now clear",
    "plan_search": "Planning the search",
    "fetch_postings": "Searching job postings",
    "broaden": "Too few relevant postings: widening the search",
    "analyse": "Analysing pay and reading skills from the postings. This is the longest step",
    "write_brief": "Writing the brief",
    "stop_gracefully": "Stopping: there is not enough information to search",
}


@dataclass(frozen=True)
class Stage:
    key: str
    label: str
    state: str          # pending | active | waiting | done | skipped
    note: str = ""


def _times(count: int) -> str:
    return "broadened once" if count == 1 else f"broadened {count} times"


class Progress:
    def __init__(self) -> None:
        self._state = {key: "pending" for key, _ in STAGES}
        self.broadened = 0

    def start(self, node: str) -> None:
        stage = NODE_STAGE.get(node)
        if not stage:
            return
        if node == "broaden":
            self.broadened += 1
        for key, _ in STAGES:
            if key == stage:
                break
            if self._state[key] in ("active", "waiting"):
                self._state[key] = "done"
            elif self._state[key] == "pending":
                self._state[key] = "skipped"
        self._state[stage] = "active"

    def wait(self) -> None:
        """The graph is paused at an interrupt."""
        self._state.update(understand="done", clarify="waiting")

    def finish(self) -> None:
        for key, state in self._state.items():
            if state != "skipped":
                self._state[key] = "skipped" if state == "pending" else "done"

    def stages(self) -> list[Stage]:
        notes = {"clarify": "needs your answer" if self._state["clarify"] == "waiting" else "",
                 "search": _times(self.broadened) if self.broadened else ""}
        return [Stage(key, label, self._state[key], notes.get(key, "")) for key, label in STAGES]


def from_report(report) -> Progress:
    """The stages a finished run actually went through."""
    notes = report.brief.get("run_notes", [])
    progress = Progress()
    progress.start("intake")
    if any(n.startswith("Asked: ") for n in notes):
        progress.start("clarify")
    if any(n.startswith("Search") and n != "Search results could not be saved to the local cache."
           for n in notes):
        progress.start("plan_search")
        for _ in [n for n in notes if "(attempt " in n]:
            progress.start("broaden")
        progress.start("analyse")
        progress.start("write_brief")
    else:
        progress.start("stop_gracefully")
    progress.finish()
    return progress
