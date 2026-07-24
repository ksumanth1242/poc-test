#!/usr/bin/env python3
"""
Promise Ledger / TrueUp — web UI.

A thin Flask wrapper over the existing POC pipeline in run_poc.py so you can
run the two-step mechanic (extract -> classify -> grade) from the browser and
inspect the transcript, evidence, commitments, verdicts, and grading visually.

Usage (local):
    py -m pip install -r requirements.txt
    py app.py
    # then open http://127.0.0.1:5000

Production (Render):
    gunicorn app:app
"""

import os
import secrets
from functools import wraps

from flask import (
    Flask,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

import fetch_github_items
import fetch_jira_tickets
import run_poc

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)


def _expected_password() -> str:
    return os.environ.get("APP_PASSWORD", "").strip()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("authenticated"):
            if request.path.startswith("/api/"):
                return jsonify({"error": "Unauthorized"}), 401
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


@app.get("/login")
def login():
    if session.get("authenticated"):
        return redirect(url_for("index"))
    return render_template("login.html", error=None)


@app.post("/login")
def login_submit():
    expected = _expected_password()
    if not expected:
        return render_template(
            "login.html",
            error="APP_PASSWORD is not configured on the server.",
        ), 500

    submitted = request.form.get("password", "")
    if secrets.compare_digest(submitted, expected):
        session["authenticated"] = True
        next_url = request.args.get("next") or url_for("index")
        if not next_url.startswith("/"):
            next_url = url_for("index")
        return redirect(next_url)

    return render_template("login.html", error="Incorrect password."), 401


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.get("/")
@login_required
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
@login_required
def api_run():
    try:
        return jsonify(run_poc.run_pipeline())
    except Exception as exc:  # surface the failure to the UI instead of a 500 page
        return jsonify({"error": str(exc)}), 500


@app.get("/api/jira-tickets")
@login_required
def api_jira_tickets():
    try:
        issues = fetch_jira_tickets.fetch_my_issues()
        spaces = fetch_jira_tickets.fetch_all_spaces_board_stats()
    except Exception as exc:  # surface the failure to the UI instead of a 500 page
        return jsonify({"error": str(exc)}), 500
    tickets = [fetch_jira_tickets.to_summary(issue) for issue in issues]
    overall = fetch_jira_tickets.aggregate_board_stats(spaces)
    return jsonify(
        {
            "tickets": tickets,
            "count": len(tickets),
            "spaces": spaces,
            "overall": overall,
        }
    )


@app.get("/api/jira-tickets/<key>")
@login_required
def api_jira_ticket_detail(key):
    try:
        detail = fetch_jira_tickets.fetch_issue_detail(key)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
    return jsonify(detail)


@app.get("/api/github-items")
@login_required
def api_github_items():
    try:
        items = fetch_github_items.fetch_my_items()
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
    summaries = [fetch_github_items.to_summary(item) for item in items]
    return jsonify({"items": summaries, "count": len(summaries)})


@app.get("/api/github-items/<owner>/<repo>/<int:number>")
@login_required
def api_github_item_detail(owner, repo, number):
    try:
        detail = fetch_github_items.fetch_item_detail(owner, repo, number)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
    return jsonify(detail)


if __name__ == "__main__":
    app.run(debug=True, port=5000)
