# PROGRESS — development handover

_Last updated: after Module 2 (committed locally, not pushed). Next: Module 3. Keep current after each major module._

## Current status
Feasibility done; data/config/LLM foundation built and tested. No end-to-end graph yet.

## Completed modules & tests
- **Feasibility spike** (`spikes/feasibility.py`, throwaway) — all 8 checks PASS. Adzuna + Groq verified.
- **Module 1 — `scout/state.py`** — Pydantic models + `ScoutState` TypedDict. Refined: optional essentials + `missing_essentials()`, no silent `"gb"`, conservative salary-predicted flag.
- **Module 2a — `scout/config.py`** — `Config` dataclass + `from_env()` (configurable budgets/thresholds).
- **Module 2b — `scout/llm.py`** — `make_llm()` (Groq primary/fallback) + `safe_structured_invoke()` (fallback-on-malformed → None, never fabricates).
- **Tests: 22 passing** (`pytest tests/ -q`), all offline (no API/quota used).

## Approved architecture (see docs/DESIGN.md for full ADRs)
Single LangGraph `StateGraph`; deterministic graph + LLM-in-nodes; Python owns all math; HITL via
`interrupt()`/`Command(resume=...)` + `MemorySaver`; model-driven Adzuna fetch bounded by graph;
per-metric confidence; demand-side-only outlook; CLI-first (UI/deploy gated, last).

## Remaining tasks (priority order)
1. **Module 3 — `scout/tools/adzuna.py`** — cached, budget-aware `search_jobs` `@tool`; provider-modular; key-safe; cache-vs-live flag. Tests use fixtures (no live calls).
2. **Module 4 — `scout/analysis/*`** — `dedup`, `relevance` (separate), `salary`, `skills`, `confidence`, `outlook` (+unit tests).
3. **Module 5 — nodes** — intake, clarify+revalidate, stop_gracefully, plan, fetch, broaden, analyse, write.
4. **Module 6 — `scout/graph.py`** — wire StateGraph, 2 conditional edges, interrupt, MemorySaver.
5. **Module 7 — `scout/cli.py`** — entry; load `.env`; pause/resume loop.
6. End-to-end: clear ("Data Analyst, Bangalore") + ambiguous ("Engineer, Texas") → 2 runs in `samples/`.
7. Edge-case hardening (>200 batch, niche, vague answer, 429/timeout, empty).
8. README + 1-page write-up (from DESIGN) + demo recording.
9. (Gated, optional) Streamlit pause UI → deploy.

## Known limitations / open issues
- Adzuna account PENDING ACTIVATION; only 25 test calls total.
- Groq lists no llama-3.3; using `openai/gpt-oss-120b` (must stay pinned via `GROQ_MODEL`; models can be renamed).
- Structured-output verified for compatibility, not reliability-at-scale (handled by fallback + retries).
- Salary assumed annual/local currency (verified from sample data; documented).
- `MemorySaver` is in-process (not durable across restarts) — acceptable, noted in write-up.

## Adzuna call usage
**2 live calls used (of 25).** ~23 remaining. Cached responses in `spikes/_out/` reused offline.

## Exact next task
Implement `scout/tools/adzuna.py`: a cached, budget-aware, key-safe `search_jobs(what, where, country)`
`@tool` behind a small provider-modular client; increment/cap live calls (retries included), flag
cache-vs-live, map results via `Posting.from_adzuna`. Add unit tests using a saved fixture (no live calls).
