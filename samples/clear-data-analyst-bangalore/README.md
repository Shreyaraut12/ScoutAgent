# Sample run: We need to hire a Data Analyst in Bangalore

## Request
`We need to hire a Data Analyst in Bangalore`

## Clarification answers
None: the request was clear.

## Command
```powershell
python -m scout.cli "We need to hire a Data Analyst in Bangalore" --cached-only --thread-id demo-clear
```

## Data provenance
- Job postings: real Adzuna API responses, replayed from the local cache for this run (no new Adzuna call).
- **Data retrieved: 2026-12-12 17:07 UTC.** These cache entries predate stored timestamps, so the time is the cache file's modification time.
- A later replay can keep fewer postings: the date window is measured from the day of the run.
- Language model: live Groq calls (`openai/gpt-oss-120b`, fallback `openai/gpt-oss-20b`); 6 calls.
- All numbers in the brief were computed in Python from `evidence.json`.
- 39 postings analysed, created 2026-11-12 to 2026-12-12.
- Nothing was mocked or edited by hand.

## Files
`brief.md`, `brief.json`, `evidence.json`, `console.txt`.
