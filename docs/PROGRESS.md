# PROGRESS — development handover

_Last updated: frozen for deployment after final verification (2026-12-13), uncommitted and awaiting approval. Keep current after each major module._

## Current status
Feasibility done; data/config/LLM foundation, Adzuna tool, analysis, nodes and graph built and tested. The graph runs end to end; the CLI and the Streamlit app work end to end. Backend frozen.

## Completed modules & tests
- **Feasibility spike** — all 8 checks passed (Adzuna + Groq); the script has since been removed.
- **Module 1 — `scout/state.py`** — Pydantic models + `ScoutState` TypedDict. Refined: optional essentials + `missing_essentials()`, no silent `"gb"`, conservative salary-predicted flag.
- **Module 2a — `scout/config.py`** — `Config` dataclass + `from_env()` (configurable budgets/thresholds).
- **Module 2b — `scout/llm.py`** — `make_llm()` (Groq primary/fallback) + `safe_structured_invoke()` (fallback-on-malformed → None, never fabricates).
- **Module 3 — `scout/tools/adzuna.py`** — `AdzunaClient` (behind `JobSearchProvider` protocol) + `make_search_jobs_tool()`; disk cache `.cache/adzuna/`, per-run and cross-run budgets, one retry, sanitized responses.
- **Module 4 — `scout/analysis/*`** — `dedup`, `relevance`, `salary`, `skills`, `confidence`, `demand` (employers, recency), `outlook`. Pure Python.
- **Module 5 — `scout/nodes/*`** — intake, clarify + revalidate, plan, fetch (model tool call), broaden, analyse, write + stop_gracefully + `render_markdown`.
- **Module 6 — `scout/graph.py`** — typed StateGraph, conditional edges, `interrupt()`/`Command(resume=)`, `MemorySaver`; `start` / `resume` / `pending_questions` / `new_thread_id`.
- **CLI — `scout/cli.py`** (Module 7 in DESIGN §9 order) — pause/resume on one thread; writes `reports/<thread>/brief.json`, `brief.md`, `evidence.json` (gitignored); `--cached-only`, `--answer`.
- **Hardening** — exact/multiple locations (`analysis/geography.py`), posting-date range and date broadening (`analysis/dates.py`), Python-written summary, stricter skills, retry before fallback.
- **Module 7 — `app.py` + `scout/ui/`** — live research only (no login, no demo screen), chat clarification over `interrupt()`/resume, workflow indicator from graph node events, resolved role/location heading, rupee formatting, skill coverage and downloads. Web runs are capped at 3 Adzuna calls. Adzuna is credited on screen and in the Markdown brief. Live acceptance tests by the user passed.
- **Tests: 438 passing** (`pytest tests/ -q`), all offline (scripted LLM, fake HTTP).
- **Samples** — `samples/` holds two recorded runs (cached Adzuna data retrieved 2026-12-12, live Groq); each README states its provenance. `tests/test_samples.py` recomputes their figures.

## Approved architecture (see docs/DESIGN.md for full ADRs)
Single LangGraph `StateGraph`; deterministic graph + LLM-in-nodes; Python owns all math; HITL via
`interrupt()`/`Command(resume=...)` + `MemorySaver`; model-driven Adzuna fetch bounded by graph;
per-metric confidence; demand-side-only outlook; CLI-first, then Streamlit.

## Remaining tasks (priority order)
1. Commit, push and deployment, each approved.
2. 1-page write-up (from DESIGN) + demo recording.

## Known limitations / open issues
- Adzuna works; 25 test calls in total.
- Groq lists no llama-3.3; using `openai/gpt-oss-120b` (must stay pinned via `GROQ_MODEL`; models can be renamed).
- Structured-output verified for compatibility, not reliability-at-scale (handled by fallback + retries).
- Salary assumed annual/local currency (verified from sample data; documented).
- `MemorySaver` is in-process (not durable across restarts) — acceptable, noted in write-up.

## Adzuna call usage
**6 live calls used (of 25)** per the local ledger `.cache/adzuna/usage.json`; the app stops at `max_total_api_calls`=20 (14 more on this machine). A hosted copy starts its own ledger at zero, so count its calls separately.
Cached (free) with the 30-day filter: `data analyst`/`Bangalore`/`in` and `engineer`/`Texas`/`us`, page 1.

## Module 3 notes for later modules
- **Fetch node must check the model's `where`/`country` against the approved plan** — the tool accepts whatever non-blank location it is given (ADR-8).
- `message.artifact` is a `SearchResult` (postings, match_count, from_cache, api_calls, error); the model sees only a one-line summary.
- Cache key includes `max_days_old`: leave it unset on the first search to reuse the cached samples.
- Use one `AdzunaClient` per run; add its `calls_made` to state `api_calls_made`.
- Descriptions are Adzuna snippets (truncated), so skill counts will be a lower bound.
- `utm_*` params are stripped from `redirect_url` (they carry the app id). Old `spikes/_out/` files still contain it: keep them uncommitted.

## Independent review remediation (done)
| Finding | Status | Note |
|---|---|---|
| M1 relevance | Fixed | phrase matching; strict on near-synonyms |
| M2 country | Fixed | short built-in place list; unknown places are asked |
| M3 invented role | Fixed | every role word must come from the user |
| M4 date boundaries | Fixed | exact, timezone-aware |
| M5 date wording | Fixed | unsupported wording is asked; latest wins |
| M6 outlook baseline | Fixed | stored explicitly |
| M7 skill evidence | Fixed | `skill_evidence`, `processed_posting_ids` exported |
| M8 concentration | Mitigated | disclosed and confidence lowered; sample unchanged |
| M9 cache freshness | Fixed | old legacy entries take the file time |
| M10 quota race | Fixed | file lock, tested with 6 processes |
| m1 unused target | Deferred | floor documented as the stop rule (ADR-25) |
| m2, m4, m5 | Fixed | |
| m3 seniority | Mitigated | disclosed; not filtered |
| m6 stale progress doc | Fixed | |
| m7, m8 hostile data | Fixed | escaped Markdown, http(s) links, bad rows skipped |
| m9 overwrite | Fixed | `--overwrite` required |

Also deferred: skill = textual occurrence, not proven requirement; residual prompt-injection risk in
extraction; a 429 asking for a long wait is still retried after 30 s (wastes a call); no live
Adzuna call since these changes (client covered by fake HTTP only); `--help` needs `GROQ_API_KEY`;
"Delhi NCR" matches nothing; a paused run is lost when the program exits.

## Behaviour to include in the write-up
- Role and location come from the user's words; unsure readings are asked about.
- Clarification: at most 2 asks, then an honest stop or a search with a note (broad role).
- Tool calls outside the approved title/location/country are replaced with the approved values.
- Broadening (max 2): another title or next page, then a wider date range (30 → 90 → 180 days).
- Summary numbers are Python's. The model's interpretation is optional, labelled, and often absent.
- LLM budget 16 per run; Groq free tier: 8,000 tokens/minute and 200,000/day on the primary model.

## Exact next task
Wait for approval to commit, then to push, then deploy. Entry point `app.py`, Python 3.12, secrets in
README "Deploying to Streamlit Community Cloud".

Deployment readiness:
- [x] Tests pass; fresh install checked; no secrets in files or history
- [x] Live acceptance tests and the three downloads reviewed by the user
- [x] Adzuna credited; data restrictions recorded in the README
- [ ] Data-use position accepted (README, "Adzuna data: attribution and terms")
- [ ] Commit and push, each approved
- [ ] Host secrets set and one hosted smoke test run

Known backend issue, not changed: a clarification answer with filler words is read as part of the
place name (`analysis/geography.py`). The web app trims common filler; the CLI does not.

After that: one-page write-up and demo recording.

Optional, no code change: rerun `samples/ambiguous-engineer-texas` on the primary model once its
daily quota allows (current sample: skills read for 15 of 44 postings, fallback model).
