# Sample run: Engineer, Texas

## Request
`Engineer, Texas`

## Clarification answers
1. Just engineer, any discipline
2. All engineering disciplines, keep it as engineer

## Command
```powershell
python -m scout.cli "Engineer, Texas" --cached-only --thread-id demo-ambiguous
```

## Data provenance
- Job postings: real Adzuna API responses, replayed from the local cache for this run (no new Adzuna call).
- **Data retrieved: 2026-12-12 17:08 UTC.** These cache entries predate stored timestamps, so the time is the cache file's modification time.
- A later replay can keep fewer postings: the date window is measured from the day of the run.
- Language model: live Groq calls with `GROQ_MODEL=openai/gpt-oss-20b`; 13 calls. The primary `openai/gpt-oss-120b` had reached its free-tier daily token limit.
- All numbers in the brief were computed in Python from `evidence.json`.
- 44 postings analysed, created 2026-11-19 to 2026-12-12.
- Nothing was mocked or edited by hand.

## Known gap in this run
Skills were read from only 15 of 44 postings, so it lists no top skills: the fallback model often returns no structured output. The brief states this itself. Salary, employer, age and outlook figures do not depend on the model. A second attempt gave the same coverage.

## Files
`brief.md`, `brief.json`, `evidence.json`, `console.txt`.
