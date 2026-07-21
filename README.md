# Promise Ledger (TrueUp) — POC

Proves the core mechanic before you commit 6 days to building it:

**transcript -> extracted commitments -> matched against evidence -> verdict per commitment**

This is Day 0 from the build plan: validate before building anything else.

## What's in here

- `data/sample_transcript.txt` — a sprint planning meeting with 4 real commitments
  and 1 non-commitment ("we might look into caching...") that should NOT be extracted
- `data/sample_evidence.txt` — Jira tickets + GitHub PRs, static text standing in
  for real API pulls
- `data/answer_key.json` — the expected verdict for each commitment, so you can
  objectively grade the output
- `prompts/extract_commitments_v1.txt` — Step A prompt
- `prompts/classify_verdict_v1.txt` — Step B prompt
- `run_poc.py` — runs both steps against the sample data and grades the result

## How to run it

```bash
cp .env.example .env        # then fill in your real key
export ANTHROPIC_API_KEY=sk-ant-...
pip install -r requirements.txt
python run_poc.py
```

## Pass bar

At least 3 of the 4 verdicts below match, and Step A doesn't invent commitments
or extract the "caching" idea as if it were committed:

| Commitment | Expected verdict | Why |
|---|---|---|
| Rate limiting, 100/min, Redis-backed | Fulfilled | Matches exactly |
| Retry logic, exponential backoff | Fulfilled | Matches exactly |
| Webhook scoped to success/failed only | **Changed** | PR also ships "pending", which was explicitly descoped |
| Test cases for rate-limit boundaries | **Missed** | Ticket still in Backlog |

## If it passes

You have real grounds to lock the idea and move to Day 1 (repo scaffold,
instrumentation wrapper, real Jira/GitHub API wiring) — see the build plan.

## If it doesn't pass

Don't panic — that's exactly what a POC is for. Note which step broke:
- Wrong or missing extraction → tighten `extract_commitments_v1.txt`
- Right extraction, wrong verdict → tighten `classify_verdict_v1.txt` or the
  verdict definitions themselves
- Hallucinated detail not in the source text → add an explicit "don't invent"
  instruction and re-test

## What this POC does NOT test yet (fine to skip for now)

- Real Jira/GitHub API pulls (uses static text instead)
- UI/dashboard rendering
- Multiple commitments referencing the same ticket
- Ambiguous commitments (vague language, no clear owner)
- Token/cost measurement per call
