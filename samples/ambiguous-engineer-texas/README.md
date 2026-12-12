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
- Job postings: real Adzuna API responses, fetched live on 2026-12-12 and replayed from the local cache for this run (no new Adzuna call).
- Language model: live Groq calls (`openai/gpt-oss-120b`, fallback `openai/gpt-oss-20b`); 9 calls.
- All numbers in the brief were computed in Python from `evidence.json`.
- 44 postings analysed, created 2026-11-19 to 2026-12-12.
- Nothing was mocked or edited by hand.

## Files
`brief.md`, `brief.json`, `evidence.json`, `console.txt`.
