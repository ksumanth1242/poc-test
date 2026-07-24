#!/usr/bin/env python3
"""
Fetch your GitHub issues and pull requests (assigned to you across every repo
your token can see) plus full per-item detail: description, comments, linked
work items (cross-referenced issues/PRs), activity history, and — for pull
requests — reviews and commits.

Usage:
    Add to .env: GITHUB_TOKEN
    python fetch_github_items.py
"""

import os
import sys
from pathlib import Path

import requests

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BASE_DIR = Path(__file__).parent
API_ROOT = "https://api.github.com"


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


def _client():
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("Set GITHUB_TOKEN in .env")
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    return headers


def fetch_my_items(max_results: int = 50) -> list:
    """Issues + PRs assigned to the token's own account, across all repos."""
    headers = _client()
    resp = requests.get(
        f"{API_ROOT}/issues",
        headers=headers,
        params={"filter": "assigned", "state": "all", "per_page": max_results},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def to_summary(item: dict) -> dict:
    repo_full_name = item["repository"]["full_name"]
    is_pr = "pull_request" in item
    state = item["state"]
    if is_pr and item["pull_request"].get("merged_at"):
        state = "merged"
    elif is_pr and item.get("draft"):
        state = "draft"
    return {
        "key": f"{repo_full_name}#{item['number']}",
        "owner": repo_full_name.split("/")[0],
        "repo": repo_full_name.split("/")[1],
        "number": item["number"],
        "title": item["title"],
        "status": state,
        "type": "Pull Request" if is_pr else "Issue",
        "url": item["html_url"],
    }


def fetch_item_detail(owner: str, repo: str, number: int) -> dict:
    headers = _client()
    base = f"{API_ROOT}/repos/{owner}/{repo}"

    issue_resp = requests.get(f"{base}/issues/{number}", headers=headers, timeout=30)
    issue_resp.raise_for_status()
    issue = issue_resp.json()
    is_pr = "pull_request" in issue

    comment_resp = requests.get(f"{base}/issues/{number}/comments", headers=headers, timeout=30)
    comment_resp.raise_for_status()
    comments = comment_resp.json()

    timeline_resp = requests.get(
        f"{base}/issues/{number}/timeline",
        headers={**headers, "Accept": "application/vnd.github.mockingbird-preview+json"},
        timeout=30,
    )
    timeline_resp.raise_for_status()
    timeline = timeline_resp.json()

    reviews, commits = [], []
    if is_pr:
        review_resp = requests.get(f"{base}/pulls/{number}/reviews", headers=headers, timeout=30)
        review_resp.raise_for_status()
        reviews = review_resp.json()

        commit_resp = requests.get(f"{base}/pulls/{number}/commits", headers=headers, timeout=30)
        commit_resp.raise_for_status()
        commits = commit_resp.json()

    return _normalize_detail(issue, is_pr, comments, timeline, reviews, commits)


def _normalize_detail(issue, is_pr, comments, timeline, reviews, commits) -> dict:
    linked_issues = []
    activity = []
    for event in timeline:
        event_type = event.get("event")
        actor = (event.get("actor") or {}).get("login")
        created = event.get("created_at")

        if event_type == "cross-referenced":
            source = event.get("source", {}).get("issue")
            if source:
                linked_issues.append(
                    {
                        "key": f"{source['repository']['full_name']}#{source['number']}",
                        "title": source["title"],
                        "status": source["state"],
                        "url": source["html_url"],
                    }
                )
            continue

        if event_type in ("labeled", "unlabeled"):
            detail = f"{event_type}: {event.get('label', {}).get('name')}"
        elif event_type == "assigned" or event_type == "unassigned":
            detail = f"{event_type}: {(event.get('assignee') or {}).get('login')}"
        elif event_type in ("closed", "reopened", "merged", "review_requested", "ready_for_review"):
            detail = event_type
        else:
            detail = event_type

        if detail and created:
            activity.append({"author": actor, "created": created, "detail": detail})

    comment_list = [
        {"author": c["user"]["login"], "created": c["created_at"], "body": c["body"] or ""}
        for c in comments
    ]

    review_list = [
        {
            "author": r["user"]["login"],
            "state": r["state"],
            "submitted_at": r.get("submitted_at"),
            "body": r.get("body") or "",
        }
        for r in reviews
    ]

    commit_list = [
        {
            "sha": c["sha"][:7],
            "author": (c.get("commit", {}).get("author") or {}).get("name"),
            "date": (c.get("commit", {}).get("author") or {}).get("date"),
            "message": c.get("commit", {}).get("message", "").splitlines()[0],
        }
        for c in commits
    ]

    fields = issue
    return {
        "key": f"{fields['repository_url'].split('/repos/')[-1]}#{fields['number']}"
        if "repository_url" in fields
        else f"#{fields['number']}",
        "title": fields["title"],
        "status": fields["state"],
        "type": "Pull Request" if is_pr else "Issue",
        "author": (fields.get("user") or {}).get("login"),
        "assignees": [a["login"] for a in fields.get("assignees", []) or []],
        "labels": [l["name"] for l in fields.get("labels", []) or []],
        "created": fields.get("created_at"),
        "updated": fields.get("updated_at"),
        "description": fields.get("body") or "(no description)",
        "linked_issues": linked_issues,
        "comments": comment_list,
        "activity": activity,
        "reviews": review_list,
        "commits": commit_list,
    }


def format_item(item: dict) -> str:
    return (
        f"=== {item['key']} ===\n"
        f"Title: {item['title']}\n"
        f"Type: {item['type']}\n"
        f"Status: {item['status']}\n"
    )


def main():
    try:
        items = fetch_my_items()
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        sys.exit(1)
    if not items:
        print("No issues or PRs found assigned to you.")
        return
    print("\n".join(format_item(to_summary(item)) for item in items))


if __name__ == "__main__":
    main()
