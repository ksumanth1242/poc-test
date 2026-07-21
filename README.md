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
- `run_poc.py` — CLI runner for both steps against the sample data
- `app.py` — password-protected Flask UI over the same pipeline

## Environment

```bash
cp .env.example .env
```

Set these in `.env` (or Render dashboard secrets — never commit real values):

| Variable | Purpose |
|---|---|
| `BEDROCK_API_KEY` | Bedrock API bearer token |
| `AWS_BEDROCK_REGION` | e.g. `us-east-1` |
| `BEDROCK_MODEL_ID` | Model id for converse |
| `APP_PASSWORD` | Shared password for the web UI |
| `SECRET_KEY` | Flask session signing (optional locally) |

## How to run locally

```bash
pip install -r requirements.txt
python run_poc.py          # CLI
python app.py              # UI at http://127.0.0.1:5000
```

Open the UI, enter `APP_PASSWORD`, then click **Run analysis**.

## Deploy to Render (free)

1. Push this repo to GitHub.
2. In [Render](https://dashboard.render.com), create a **Blueprint** from `render.yaml`, or a **Web Service** pointing at the repo:
   - Build: `pip install -r requirements.txt`
   - Start: `gunicorn app:app`
   - Instance: **Free**
3. Set secrets in the Render dashboard: `BEDROCK_API_KEY`, `AWS_BEDROCK_REGION`, `BEDROCK_MODEL_ID`, `APP_PASSWORD`.
4. Share the `*.onrender.com` URL plus the shared password.

Free tier sleeps after ~15 minutes idle; the first request after sleep can take about a minute.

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
- Multiple commitments referencing the same ticket
- Ambiguous commitments (vague language, no clear owner)
- Token/cost measurement per call
