#!/usr/bin/env python3
"""
Fetch your Jira tickets (assigned to you) and print them in the same
=== JIRA-XXX === text format as data/sample_evidence.txt, so the output can
be pasted straight in as real evidence for the pipeline.

Usage:
    Add to .env: JIRA_BASE_URL, JIRA_EMAIL, JIRA_API_TOKEN
    python fetch_jira_tickets.py
"""

import base64
import os
import sys
from pathlib import Path

import requests

# Windows consoles default to cp1252; force UTF-8 so arrows, em dashes etc. render.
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


def _adf_to_text(node) -> str:
    """Minimal Atlassian Document Format -> plain text extractor (Jira Cloud
    descriptions come back as ADF, not plain strings)."""
    if not isinstance(node, dict):
        return str(node) if node else ""
    if node.get("type") == "text":
        return node.get("text", "")
    parts = [_adf_to_text(child) for child in node.get("content", []) or []]
    return " ".join(p for p in parts if p)


def _client():
    base_url = os.environ.get("JIRA_BASE_URL", "").rstrip("/")
    email = os.environ.get("JIRA_EMAIL")
    token = os.environ.get("JIRA_API_TOKEN")
    if not base_url or not email or not token:
        raise RuntimeError("Set JIRA_BASE_URL, JIRA_EMAIL, and JIRA_API_TOKEN in .env")

    auth = base64.b64encode(f"{email}:{token}".encode()).decode()
    headers = {"Authorization": f"Basic {auth}", "Accept": "application/json"}
    return base_url, headers


def fetch_my_issues(max_results: int = 50) -> list:
    base_url, headers = _client()

    resp = requests.get(
        f"{base_url}/rest/api/3/search/jql",
        headers=headers,
        params={
            "jql": "assignee = currentUser() ORDER BY updated DESC",
            "maxResults": max_results,
            "fields": "summary,status,description",
        },
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json().get("issues", [])


def fetch_issue_detail(key: str) -> dict:
    """Full detail for one ticket: description, subtasks, linked work items,
    Confluence links, comments, work log, and activity history."""
    base_url, headers = _client()

    issue_resp = requests.get(
        f"{base_url}/rest/api/3/issue/{key}",
        headers=headers,
        params={
            "fields": "summary,status,description,subtasks,issuelinks,"
            "priority,assignee,reporter,created,updated",
            "expand": "changelog",
        },
        timeout=30,
    )
    issue_resp.raise_for_status()
    issue = issue_resp.json()

    comment_resp = requests.get(
        f"{base_url}/rest/api/3/issue/{key}/comment", headers=headers, timeout=30
    )
    comment_resp.raise_for_status()
    comments = comment_resp.json().get("comments", [])

    worklog_resp = requests.get(
        f"{base_url}/rest/api/3/issue/{key}/worklog", headers=headers, timeout=30
    )
    worklog_resp.raise_for_status()
    worklogs = worklog_resp.json().get("worklogs", [])

    try:
        remote_resp = requests.get(
            f"{base_url}/rest/api/3/issue/{key}/remotelink", headers=headers, timeout=30
        )
        remote_resp.raise_for_status()
        remote_links = remote_resp.json()
    except requests.exceptions.HTTPError:
        # Remote links (Confluence, etc.) aren't enabled/permitted on every
        # instance — degrade to an empty list instead of failing the whole page.
        remote_links = []

    return _normalize_detail(issue, comments, worklogs, remote_links)


def _person(p):
    return p.get("displayName") if p else None


def _normalize_detail(issue: dict, comments: list, worklogs: list, remote_links: list) -> dict:
    fields = issue["fields"]

    subtasks = [
        {
            "key": st["key"],
            "title": st["fields"]["summary"],
            "status": st["fields"]["status"]["name"],
        }
        for st in fields.get("subtasks", []) or []
    ]

    linked_issues = []
    for link in fields.get("issuelinks", []) or []:
        other = link.get("outwardIssue") or link.get("inwardIssue")
        if not other:
            continue
        relation = link["type"]["outward"] if "outwardIssue" in link else link["type"]["inward"]
        linked_issues.append(
            {
                "key": other["key"],
                "title": other["fields"]["summary"],
                "status": other["fields"]["status"]["name"],
                "relation": relation,
            }
        )

    confluence_links = [
        {"title": rl["object"]["title"], "url": rl["object"]["url"]}
        for rl in remote_links
        if rl.get("object", {}).get("url")
    ]

    comment_list = [
        {
            "author": _person(c.get("author")),
            "created": c.get("created"),
            "body": _adf_to_text(c.get("body")).strip(),
        }
        for c in comments
    ]

    worklog_list = [
        {
            "author": _person(w.get("author")),
            "started": w.get("started"),
            "time_spent": w.get("timeSpent"),
            "comment": _adf_to_text(w.get("comment")).strip() if w.get("comment") else "",
        }
        for w in worklogs
    ]

    activity = []
    for history in (issue.get("changelog", {}) or {}).get("histories", []):
        changes = [
            f"{item.get('field')}: {item.get('fromString') or '(none)'} -> {item.get('toString') or '(none)'}"
            for item in history.get("items", [])
        ]
        activity.append(
            {
                "author": _person(history.get("author")),
                "created": history.get("created"),
                "changes": changes,
            }
        )

    return {
        "key": issue["key"],
        "title": fields["summary"],
        "status": fields["status"]["name"],
        "priority": (fields.get("priority") or {}).get("name"),
        "assignee": _person(fields.get("assignee")),
        "reporter": _person(fields.get("reporter")),
        "created": fields.get("created"),
        "updated": fields.get("updated"),
        "description": _adf_to_text(fields.get("description")).strip() or "(no description)",
        "subtasks": subtasks,
        "linked_issues": linked_issues,
        "confluence_links": confluence_links,
        "comments": comment_list,
        "worklog": worklog_list,
        "activity": activity,
    }


BOARD_STAGES = [
    "To Do",
    "In Progress",
    "Dev Review",
    "Code Review",
    "Ready for QA",
    "QA in Progress",
    "Product Review",
    "Release",
]


def _normalize_status(s: str) -> str:
    return "".join(ch for ch in s.lower() if ch.isalnum())


_STAGE_LOOKUP = {_normalize_status(stage): stage for stage in BOARD_STAGES}


def compute_board_stats(tickets: list) -> dict:
    """Bucket ticket summaries (each with a "status") into the fixed board
    stages, plus an Other catch-all so nothing fetched is silently dropped."""
    counts = {stage: 0 for stage in BOARD_STAGES}
    other = 0
    for t in tickets:
        stage = _STAGE_LOOKUP.get(_normalize_status(t["status"]))
        if stage:
            counts[stage] += 1
        else:
            other += 1
    return {
        "stages": [{"label": stage, "count": counts[stage]} for stage in BOARD_STAGES],
        "other": other,
    }


def fetch_projects(max_results: int = 50) -> list:
    """Every Jira project ('space') this account can see."""
    base_url, headers = _client()
    resp = requests.get(
        f"{base_url}/rest/api/3/project/search",
        headers=headers,
        params={"maxResults": max_results},
        timeout=30,
    )
    resp.raise_for_status()
    return [{"key": p["key"], "name": p["name"]} for p in resp.json().get("values", [])]


def fetch_board_id(project_key: str):
    """The Agile board backing a project, if any (Jira 'Board' tab)."""
    base_url, headers = _client()
    resp = requests.get(
        f"{base_url}/rest/agile/1.0/board",
        headers=headers,
        params={"projectKeyOrId": project_key, "maxResults": 1},
        timeout=30,
    )
    resp.raise_for_status()
    values = resp.json().get("values", [])
    return values[0]["id"] if values else None


def fetch_board_issue_statuses(board_id: int, page_size: int = 100, max_pages: int = 10) -> dict:
    """Statuses for exactly what the Jira Board tab shows: the active sprint's
    issues for a Scrum board, or the board's own filtered issue set for a
    Kanban board with no sprints. This is what makes counts match the screen,
    not an all-time project total. Capped at max_pages so one huge board can't
    hang the request; 'truncated' says whether more existed than we fetched."""
    base_url, headers = _client()

    sprint_resp = requests.get(
        f"{base_url}/rest/agile/1.0/board/{board_id}/sprint",
        headers=headers,
        params={"state": "active"},
        timeout=30,
    )
    sprint_ids = []
    if sprint_resp.status_code == 200:
        sprint_ids = [s["id"] for s in sprint_resp.json().get("values", [])]

    # A board can run parallel sprints; the Board tab shows all of them
    # combined, so every active sprint's issues need to be pulled and merged.
    issue_urls = (
        [f"{base_url}/rest/agile/1.0/sprint/{sid}/issue" for sid in sprint_ids]
        if sprint_ids
        else [f"{base_url}/rest/agile/1.0/board/{board_id}/issue"]
    )
    scope = (
        f"{len(sprint_ids)} active sprint(s)"
        if sprint_ids
        else "board (no active sprint — Kanban or no sprints)"
    )

    statuses = []
    truncated = False
    for issue_url in issue_urls:
        start_at = 0
        total = 0
        for _ in range(max_pages):
            resp = requests.get(
                issue_url,
                headers=headers,
                params={"startAt": start_at, "maxResults": page_size, "fields": "status"},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
            issues = data.get("issues", [])
            statuses.extend(i["fields"]["status"]["name"] for i in issues)
            total = data.get("total", len(statuses))
            start_at += len(issues)
            if not issues or start_at >= total:
                break
        else:
            truncated = truncated or start_at < total

    return {"statuses": statuses, "truncated": truncated, "scope": scope}


def aggregate_board_stats(spaces: list) -> dict:
    """Sum every space's board stats into one overall total across all spaces."""
    counts = {stage: 0 for stage in BOARD_STAGES}
    other = 0
    for space in spaces:
        for stage in space["stats"]["stages"]:
            counts[stage["label"]] += stage["count"]
        other += space["stats"]["other"]
    return {
        "stages": [{"label": stage, "count": counts[stage]} for stage in BOARD_STAGES],
        "other": other,
    }


def fetch_all_spaces_board_stats(max_projects: int = 20) -> list:
    """Board-level stats (all tickets on the board, not just yours) for every
    space — sourced from the Agile board/sprint, matching the Board tab exactly."""
    projects = fetch_projects(max_projects)
    result = []
    for p in projects:
        board_id = fetch_board_id(p["key"])
        if board_id is None:
            result.append(
                {
                    "key": p["key"],
                    "name": p["name"],
                    "total": 0,
                    "truncated": False,
                    "scope": "no board",
                    "stats": compute_board_stats([]),
                }
            )
            continue
        fetched = fetch_board_issue_statuses(board_id)
        stats = compute_board_stats([{"status": s} for s in fetched["statuses"]])
        result.append(
            {
                "key": p["key"],
                "name": p["name"],
                "total": len(fetched["statuses"]),
                "truncated": fetched["truncated"],
                "scope": fetched["scope"],
                "stats": stats,
            }
        )
    return result


def to_summary(issue: dict) -> dict:
    """Compact shape for UI display: key, title, status, browse link."""
    base_url = os.environ.get("JIRA_BASE_URL", "").rstrip("/")
    fields = issue["fields"]
    return {
        "key": issue["key"],
        "title": fields["summary"],
        "status": fields["status"]["name"],
        "url": f"{base_url}/browse/{issue['key']}",
    }


def format_issue(issue: dict) -> str:
    fields = issue["fields"]
    description = fields.get("description")
    desc_text = _adf_to_text(description).strip() or "(no description)"
    return (
        f"=== {issue['key']} ===\n"
        f"Title: {fields['summary']}\n"
        f"Status: {fields['status']['name']}\n"
        f"Description: {desc_text}\n"
    )


def main():
    try:
        issues = fetch_my_issues()
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        sys.exit(1)
    if not issues:
        print("No issues found assigned to you.")
        return
    print("\n".join(format_issue(issue) for issue in issues))


if __name__ == "__main__":
    main()
