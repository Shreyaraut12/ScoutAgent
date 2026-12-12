# PROGRESS — development handover

_Last updated: after Module 3 (committed locally, not pushed). Next: Module 4. Keep current after each major module._

## Current status
Feasibility done; data/config/LLM foundation and Adzuna tool built and tested. No end-to-end graph yet.

## Completed modules & tests
- **Feasibility spike** (`spikes/feasibility.py`, throwaway) — all 8 checks PASS. Adzuna + Groq verified.
- **Module 1 — `scout/state.py`** — Pydantic models + `ScoutState` TypedDict. Refined: optional essentials + `missing_essentials()`, no silent `"gb"`, conservative salary-predicted flag.
- **Module 2a — `scout/config.py`** — `Config` dataclass + `from_env()` (configurable budgets/thresholds).
- **Module 2b — `scout/llm.py`** — `make_llm()` (Groq primary/fallback) + `safe_structured_invoke()` (fallback-on-malformed → None, never fabricates).
- **Module 3 — `scout/tools/adzuna.py`** — `AdzunaClient` (behind `JobSearchProvider` protocol) + `make_search_jobs_tool()`; disk cache `.cache/adzuna/`, per-run and cross-run budgets, one retry, sanitized responses.
- **Tests: 52 passing** (`pytest tests/ -q`), all offline (no API/quota used).

## Approved architecture (see docs/DESIGN.md for full ADRs)
Single LangGraph `StateGraph`; deterministic graph + LLM-in-nodes; Python owns all math; HITL via
`interrupt()`/`Command(resume=...)` + `MemorySaver`; model-driven Adzuna fetch bounded by graph;
per-metric confidence; demand-side-only outlook; CLI-first (UI/deploy gated, last).

## Remaining tasks (priority order)
1. **Module 4 — `scout/analysis/*`** — `dedup`, `relevance` (separate), `salary`, `skills`, `confidence`, `outlook` (+unit tests).
2. **Module 5 — nodes** — intake, clarify+revalidate, stop_gracefully, plan, fetch, broaden, analyse, write.
3. **Module 6 — `scout/graph.py`** — wire StateGraph, 2 conditional edges, interrupt, MemorySaver.
4. **Module 7 — `scout/cli.py`** — entry; load `.env`; pause/resume loop.
5. End-to-end: clear ("Data Analyst, Bangalore") + ambiguous ("Engineer, Texas") → 2 runs in `samples/`.
6. Edge-case hardening (>200 batch, niche, vague answer, 429/timeout, empty).
7. README + 1-page write-up (from DESIGN) + demo recording.
8. (Gated, optional) Streamlit pause UI → deploy.

## Known limitations / open issues
- Adzuna account PENDING ACTIVATION; only 25 test calls total.
- Groq lists no llama-3.3; using `openai/gpt-oss-120b` (must stay pinned via `GROQ_MODEL`; models can be renamed).
- Structured-output verified for compatibility, not reliability-at-scale (handled by fallback + retries).
- Salary assumed annual/local currency (verified from sample data; documented).
- `MemorySaver` is in-process (not durable across restarts) — acceptable, noted in write-up.

## Adzuna call usage
**2 live calls used (of 25).** ~23 remaining at Adzuna; the client stops at `max_total_api_calls`=20 (18 more), counted in `.cache/adzuna/usage.json` (deleting it resets the count).
Already cached (free): `data analyst`/`Bangalore`/`in` and `engineer`/`Texas`/`us`, 50 postings each, with no `max_days_old`.

## Module 3 notes for later modules
- **Fetch node must check the model's `where`/`country` against the approved plan** — the tool accepts whatever non-blank location it is given (ADR-8).
- `message.artifact` is a `SearchResult` (postings, match_count, from_cache, api_calls, error); the model sees only a one-line summary.
- Cache key includes `max_days_old`: leave it unset on the first search to reuse the cached samples.
- Use one `AdzunaClient` per run; add its `calls_made` to state `api_calls_made`.
- Descriptions are Adzuna snippets (truncated), so skill counts will be a lower bound.
- `utm_*` params are stripped from `redirect_url` (they carry the app id). Old `spikes/_out/` files still contain it: keep them uncommitted.

## Exact next task
Implement `scout/analysis/*`: `dedup`, `relevance` (separate step), `salary`, `skills`, `confidence`,
`outlook` — pure Python, unit tests with inline fixtures (DESIGN §4, §8).
