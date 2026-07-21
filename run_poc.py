#!/usr/bin/env python3
"""
Promise Ledger / TrueUp — POC runner

Runs the two-step mechanic end to end against static sample data:
  Step A: transcript -> extracted commitments (LLM)
  Step B: each commitment + evidence -> verdict (LLM)

Then grades Step B's verdicts against data/answer_key.json.

Usage:
    export ANTHROPIC_API_KEY=sk-ant-...
    pip install -r requirements.txt
    python run_poc.py

Pass bar: at least 3 of 4 verdicts match the answer key, and no invented
commitments in Step A.
"""

import json
import os
import re
import sys
from pathlib import Path

import requests

# Windows consoles default to cp1252; force UTF-8 so em dashes etc. render.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BASE_DIR = Path(__file__).parent


def load_dotenv(path: Path):
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


load_dotenv(BASE_DIR / ".env")


def call_bedrock(prompt: str) -> str:
    api_key = os.environ.get("BEDROCK_API_KEY")
    region = os.environ.get("AWS_BEDROCK_REGION")
    model_id = os.environ.get("BEDROCK_MODEL_ID")
    if not api_key or not region or not model_id:
        print("ERROR: Set BEDROCK_API_KEY, AWS_BEDROCK_REGION, and BEDROCK_MODEL_ID (.env or environment).")
        sys.exit(1)

    resp = requests.post(
        f"https://bedrock-runtime.{region}.amazonaws.com/model/{model_id}/converse",
        headers={
            "Authorization": f"Bearer {api_key}",
            "content-type": "application/json",
        },
        json={
            "messages": [{"role": "user", "content": [{"text": prompt}]}],
            "inferenceConfig": {"maxTokens": 1500},
        },
        timeout=60,
    )
    resp.raise_for_status()
    data = resp.json()
    content = data.get("output", {}).get("message", {}).get("content", [])
    return "".join(block.get("text", "") for block in content)


def extract_json(text: str):
    """Strip markdown code fences if the model wraps its JSON in them."""
    cleaned = re.sub(r"^```(json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    return json.loads(cleaned)


def run_extraction(transcript: str):
    template = (BASE_DIR / "prompts" / "extract_commitments_v1.txt").read_text()
    prompt = template.replace("<<<PASTE sample_transcript.txt HERE>>>", transcript)
    raw = call_bedrock(prompt)
    return extract_json(raw)


def run_classification(commitment: dict, evidence: str):
    template = (BASE_DIR / "prompts" / "classify_verdict_v1.txt").read_text()
    prompt = (
        template.replace("<<<one commitment from Step A output>>>", json.dumps(commitment))
        .replace("<<<PASTE sample_evidence.txt HERE>>>", evidence)
    )
    raw = call_bedrock(prompt)
    return extract_json(raw)


def grade(results, answer_key):
    """Match each answer-key entry to its best extracted commitment (by id word
    overlap) and compare verdicts. Returns (matched_count, graded_rows)."""
    matched = 0
    graded = []
    unused = list(results)
    for entry in answer_key:
        entry_words = set(entry["id"].split("-"))
        best, best_score = None, 0
        for r in unused:
            commitment_words = set((r["commitment"].get("id") or "").split("-"))
            score = len(entry_words & commitment_words)
            if score > best_score:
                best, best_score = r, score
        if best is None:
            graded.append({"expected": entry, "matched": None, "got": None, "ok": False})
            continue
        unused.remove(best)
        got = best["result"].get("verdict")
        ok = got == entry["expected_verdict"]
        matched += int(ok)
        graded.append({"expected": entry, "matched": best, "got": got, "ok": ok})
    return matched, graded


def run_pipeline():
    """Run the full two-step mechanic and grading. Returns a structured dict
    that both the CLI and the web UI consume."""
    transcript = (BASE_DIR / "data" / "sample_transcript.txt").read_text()
    evidence = (BASE_DIR / "data" / "sample_evidence.txt").read_text()
    answer_key = json.loads((BASE_DIR / "data" / "answer_key.json").read_text())

    commitments = run_extraction(transcript)
    results = []
    for c in commitments:
        verdict_obj = run_classification(c, evidence)
        results.append({"commitment": c, "result": verdict_obj})

    matched, graded = grade(results, answer_key)
    return {
        "transcript": transcript,
        "evidence": evidence,
        "answer_key": answer_key,
        "commitments": commitments,
        "results": results,
        "graded": graded,
        "matched": matched,
        "total": len(answer_key),
        "passed": matched >= 3,
    }


def main():
    transcript = (BASE_DIR / "data" / "sample_transcript.txt").read_text()
    evidence = (BASE_DIR / "data" / "sample_evidence.txt").read_text()
    answer_key = json.loads((BASE_DIR / "data" / "answer_key.json").read_text())

    print("=" * 70)
    print("STEP A — Extracting commitments from transcript...")
    print("=" * 70)
    commitments = run_extraction(transcript)
    print(json.dumps(commitments, indent=2))
    print(f"\nExtracted {len(commitments)} commitment(s). Expecting 4 (not the caching idea).\n")

    print("=" * 70)
    print("STEP B — Classifying verdicts against evidence...")
    print("=" * 70)

    results = []
    for c in commitments:
        verdict_obj = run_classification(c, evidence)
        results.append({"commitment": c, "result": verdict_obj})
        print(f"\n- {c.get('description', c.get('id'))}")
        print(f"  Verdict: {verdict_obj.get('verdict')}")
        print(f"  Justification: {verdict_obj.get('justification')}")

    print("\n" + "=" * 70)
    print("GRADING against answer_key.json")
    print("=" * 70)

    matched, graded = grade(results, answer_key)
    for row in graded:
        entry = row["expected"]
        if row["matched"] is None:
            print(f"[MISS] '{entry['description']}' — no matching extracted commitment found")
            continue
        status = "PASS" if row["ok"] else "FAIL"
        print(f"[{status}] {entry['description']}: expected={entry['expected_verdict']} got={row['got']}")

    print(f"\n{matched}/{len(answer_key)} verdicts matched the answer key.")
    print("Pass bar is 3/4. " + ("PASS" if matched >= 3 else "BELOW PASS BAR — inspect Step A/B output above."))


if __name__ == "__main__":
    main()
