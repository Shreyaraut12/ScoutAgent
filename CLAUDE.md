# CLAUDE.md — working instructions for this repo

ScoutAgent is a human-in-the-loop LangGraph agent that turns a
hiring request into an evidence-backed talent-market brief. Full design + decisions: `docs/DESIGN.md`.
Live status + next task: `docs/PROGRESS.md`.

## Environment & commands
- Python 3.12 venv. Always use its interpreter: `./.venv/Scripts/python.exe`.
- Run tests: `./.venv/Scripts/python.exe -m pytest tests/ -q`
- Package root: `scout/`; tests in `tests/`; run pytest from repo root.
- Secrets in `.env` (gitignored); `.env.example` is the template. **Never print or commit API keys**, even in logs/errors.
- Keep private documents and `spikes/_out/` out of version control.

## Working agreement (persistent)
- Keep responses concise; don't restate already-approved decisions (see `docs/DESIGN.md` ADRs).
- Read only files relevant to the current task. Avoid unnecessary subagents, MCP calls, re-brainstorming.
- Build one module at a time; write + run relevant tests after each; update `docs/PROGRESS.md` after each major module.
- Detailed teaching explanations only when explicitly requested.
- Never sacrifice code quality, mandatory requirements, or testing to save tokens.

## Hard rules (must hold)
- Python computes every number; the LLM never computes a statistic (traceability).
- LLM = Groq, pinned `openai/gpt-oss-120b` (fallback `openai/gpt-oss-20b`); configured only in `scout/llm.py`.
- Adzuna account is PENDING ACTIVATION → **25 total test calls**. Cache every response; budgets in `scout/config.py`; retries count against caps; never exhaust quota. Distinguish cached vs live.
- No silent country default; no silent geo broadening (location only with explicit user approval).
- Compensation stats use disclosed, non-predicted salaries only; report disclosure rate; never drop a salary for being low.
- `query_match_counts` are per-query search matches, NOT market size; never summed as unique jobs.
- Honest fallbacks: never fabricate missing statistics or evidence; degrade with Low confidence / "not available".
- Tool-calling and structured-output stay in separate LLM nodes.
- Brief must contain exactly 5 sections: Summary, Insights, Recommendations, Hiring outlook, Run notes.
