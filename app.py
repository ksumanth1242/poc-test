#!/usr/bin/env python3
"""
Promise Ledger / TrueUp — local web UI.

A thin Flask wrapper over the existing POC pipeline in run_poc.py so you can
run the two-step mechanic (extract -> classify -> grade) from the browser and
inspect the transcript, evidence, commitments, verdicts, and grading visually.

Usage:
    py -m pip install -r requirements.txt
    py app.py
    # then open http://127.0.0.1:5000
"""

from flask import Flask, jsonify, render_template

import run_poc

app = Flask(__name__)


@app.get("/")
def index():
    transcript = (run_poc.BASE_DIR / "data" / "sample_transcript.txt").read_text()
    evidence = (run_poc.BASE_DIR / "data" / "sample_evidence.txt").read_text()
    model_id = run_poc.os.environ.get("BEDROCK_MODEL_ID", "(not set)")
    region = run_poc.os.environ.get("AWS_BEDROCK_REGION", "(not set)")
    return render_template(
        "index.html",
        transcript=transcript,
        evidence=evidence,
        model_id=model_id,
        region=region,
    )


@app.post("/api/run")
def api_run():
    try:
        return jsonify(run_poc.run_pipeline())
    except Exception as exc:  # surface the failure to the UI instead of a 500 page
        return jsonify({"error": str(exc)}), 500


if __name__ == "__main__":
    app.run(debug=True, port=5000)
