# PROGRESS — development handover

_Last updated: after the CLI and end-to-end integration (committed locally, not pushed). Next: sample runs. Keep current after each major module._

## Current status
Feasibility done; data/config/LLM foundation, Adzuna tool, analysis, nodes and graph built and tested. The graph runs end to end; the CLI works end to end.

## Completed modules & tests
- **Feasibility spike** (`spikes/feasibility.py`, throwaway) — all 8 checks PASS. Adzuna + Groq verified.
- **Module 1 — `scout/state.py`** — Pydantic models + `ScoutState` TypedDict. Refined: optional essentials + `missing_essentials()`, no silent `"gb"`, conservative salary-predicted flag.
- **Module 2a — `scout/config.py`** — `Config` dataclass + `from_env()` (configurable budgets/thresholds).
- **Module 2b — `scout/llm.py`** — `make_llm()` (Groq primary/fallback) + `safe_structured_invoke()` (fallback-on-malformed → None, never fabricates).
- **Module 3 — `scout/tools/adzuna.py`** — `AdzunaClient` (behind `JobSearchProvider` protocol) + `make_search_jobs_tool()`; disk cache `.cache/adzuna/`, per-run and cross-run budgets, one retry, sanitized responses.
- **Module 4 — `scout/analysis/*`** — `dedup`, `relevance`, `salary`, `skills`, `confidence`, `demand` (employers, recency), `outlook`. Pure Python.
- **Module 5 — `scout/nodes/*`** — intake, clarify + revalidate, plan, fetch (model tool call), broaden, analyse, write + stop_gracefully + `render_markdown`.
- **Module 6 — `scout/graph.py`** — typed StateGraph, conditional edges, `interrupt()`/`Command(resume=)`, `MemorySaver`; `start` / `resume` / `pending_questions` / `new_thread_id`.
- **CLI — `scout/cli.py`** (Module 7 in DESIGN §9 order) — pause/resume on one thread; writes `reports/<thread>/brief.json`, `brief.md`, `evidence.json` (gitignored); `--cached-only`, `--answer`.
- **Tests: 165 passing** (`pytest tests/ -q`), all offline (scripted LLM, fake HTTP).
- **CLI demo (real Groq, cached Adzuna only):** clear: no pause, 50 postings, 12 LLM calls. Ambiguous: 2 pauses, 46 postings, 14 calls. 0 live Adzuna calls. Numbers in both reports match an independent recomputation from `evidence.json`.

## Approved architecture (see docs/DESIGN.md for full ADRs)
Single LangGraph `StateGraph`; deterministic graph + LLM-in-nodes; Python owns all math; HITL via
`interrupt()`/`Command(resume=...)` + `MemorySaver`; model-driven Adzuna fetch bounded by graph;
per-metric confidence; demand-side-only outlook; CLI-first (UI/deploy gated, last).

## Remaining tasks (priority order)
1. Save the 2 sample runs in `samples/` (decide on a live "Software Engineer, Texas" call first).
2. Edge-case hardening (>200 batch, niche role, country-wide search).
3. README + 1-page write-up (from DESIGN) + demo recording.
4. (Gated, not started) Streamlit pause UI → deploy.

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

## Behaviour to include in the write-up
- Intake discards any role or location the user did not type, and restores narrower parts the model dropped ("in Austin, Texas").
- Clarification: at most 2 asks. A missing role/location then stops honestly; a still-broad role ("Engineer") is searched with a note.
- Tool calls outside the approved title/location/country are replaced with the approved values.
- Title variants must keep the role's qualifiers; broadening is variants, then page 2 (max 2).
- No date filter (`max_days_old=None`) so cached samples are reused; stale postings are flagged.
- LLM budget 16 per run (raised from 12: rate-limit retries are counted). SDK retries are off.
- Groq free tier is 8,000 tokens/minute: runs wait on 429s and can take about a minute.
- The LLM summary is replaced by a template if it has a number Python did not compute or a vague quantity.

## Known quality gaps
- Skill lists vary between runs and are weak for broad roles ("cloud-native", "software" for Engineer).
- The summary check confirms each number exists in the facts, not that it is attached to the right noun.
- A country-wide search sends the country name as Adzuna `where`; untested live.
- "Software Engineer, Texas" is not cached: that sample needs a live Adzuna call.

## Exact next task
Produce the two sample runs in `samples/`, then the README:
`python -m scout.cli "Data Analyst in Bangalore" --cached-only --out samples`
