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
- All numbers in the brief were computed in Python from the run's evidence file.
- 39 postings analysed, created 2026-11-12 to 2026-12-12.
- Nothing was mocked or edited by hand.

## Files
`brief.md`, `brief.json`, `console.txt`.

## Evidence
The raw evidence file holds Adzuna posting data and is not distributed. SHA-256 of its canonical
JSON: `357bbc9d143205a66e0056456af81715cf8ee75dc584748ed6ab214b69a02996`. With a copy at
`private_evidence/clear-data-analyst-bangalore.json`, the tests check it against this value and
recompute the figures.

Salary and vacancy data: [The Adzuna API](https://www.adzuna.co.uk/).
