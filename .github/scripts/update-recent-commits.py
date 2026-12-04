#!/usr/bin/env python3
"""Update a README section with recent public commits and push activity."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

README = Path("README.md")
START = "<!--START_SECTION:commits-->"
END = "<!--END_SECTION:commits-->"
MAX_COMMITS = 10


def github_get(url: str, token: str) -> dict | list:
    request = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "recent-commits-readme-updater",
        },
    )
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def fetch_public_events(username: str, token: str) -> list[dict]:
    """Fetch public events, which capture commits from recent pushes."""
    return github_get(
        f"https://api.github.com/users/{username}/events/public?per_page=100", token
    )


def fetch_recent_public_commits(username: str, token: str) -> list[dict]:
    """Search public commits authored by the user, including those absent from events."""
    query = urlencode(
        {
            "q": f"author:{username}",
            "sort": "committer-date",
            "order": "desc",
            "per_page": 100,
        }
    )
    result = github_get(f"https://api.github.com/search/commits?{query}", token)
    return result.get("items", [])


def markdown_text(value: str) -> str:
    # Keep a commit's subject on one line and avoid breaking Markdown links.
    value = " ".join(value.split())
    value = re.sub(r"([\\`*_{}\[\]<>|])", r"\\\1", value)
    return value or "(no commit message)"


def commit_entry(repo: str, sha: str, message: str, created_at: str) -> tuple[datetime, str, str]:
    try:
        date_time = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        date = date_time.strftime("%Y-%m-%d")
        sort_time = date_time.astimezone(timezone.utc)
    except (ValueError, TypeError):
        date = "Date unavailable"
        sort_time = datetime.min.replace(tzinfo=timezone.utc)

    short_sha = sha[:7]
    commit_url = f"https://github.com/{repo}/commit/{sha}"
    repo_url = f"https://github.com/{repo}"
    subject = markdown_text(message.splitlines()[0] if message else "")
    line = f"- **{date}** · [{repo}]({repo_url}) · [{subject} ({short_sha})]({commit_url})"
    return sort_time, sha, line


def recent_commits(events: list[dict], username: str) -> list[tuple[datetime, str, str]]:
    commits = []
    for event in events:
        if event.get("type") != "PushEvent":
            continue
        repo = event.get("repo", {}).get("name", "")
        if not repo:
            continue
        created_at = event.get("created_at", "")
        for commit in event.get("payload", {}).get("commits", []):
            sha = commit.get("sha", "")
            if sha and commit.get("distinct", True):
                commits.append(commit_entry(repo, sha, commit.get("message", ""), created_at))
    return commits


def commits_from_search(items: list[dict]) -> list[tuple[datetime, str, str]]:
    commits = []
    for item in items:
        sha = item.get("sha", "")
        repo = item.get("repository", {}).get("full_name", "")
        commit = item.get("commit", {})
        if not sha or not repo:
            continue
        author = commit.get("author") or {}
        committer = commit.get("committer") or {}
        created_at = author.get("date") or committer.get("date", "")
        commits.append(commit_entry(repo, sha, commit.get("message", ""), created_at))
    return commits


def update_readme(lines: list[str]) -> None:
    content = README.read_text(encoding="utf-8")
    section = "\n".join([START, *lines, END])

    if START in content and END in content:
        start = content.index(START)
        end = content.index(END, start) + len(END)
        updated = content[:start] + section + content[end:]
    else:
        heading = "\n\n## Recent Public Commits\n\n"
        updated = content.rstrip() + heading + section + "\n"

    if updated != content:
        README.write_text(updated, encoding="utf-8")


def main() -> int:
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    username = repository.split("/", 1)[0] if "/" in repository else ""
    token = os.environ.get("GITHUB_TOKEN", "")
    if not username or not token:
        print("GITHUB_REPOSITORY and GITHUB_TOKEN are required", file=sys.stderr)
        return 1

    commits = []
    errors = []
    for fetch, parse in (
        (lambda: fetch_recent_public_commits(username, token), commits_from_search),
        (lambda: fetch_public_events(username, token), lambda events: recent_commits(events, username)),
    ):
        try:
            commits.extend(parse(fetch()))
        except (HTTPError, URLError, TimeoutError, ValueError) as error:
            errors.append(error)
            print(f"Could not retrieve one source of public commits: {error}", file=sys.stderr)

    if len(errors) == 2:
        return 1

    unique_commits = {}
    for sort_time, sha, line in commits:
        unique_commits.setdefault(sha, (sort_time, line))
    ordered = sorted(unique_commits.values(), key=lambda item: item[0], reverse=True)
    lines = [line for _, line in ordered[:MAX_COMMITS]]
    if not lines:
        lines = ["No recent public commits found."]
    update_readme(lines)
    print(f"Updated README with {len(unique_commits)} recent public commit(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
