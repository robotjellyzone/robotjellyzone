#!/usr/bin/env python3
"""Update a README section with recent commits from the owner's public events."""

from datetime import datetime
import json
import os
from pathlib import Path
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

README = Path("README.md")
START = "<!--START_SECTION:commits-->"
END = "<!--END_SECTION:commits-->"
MAX_COMMITS = 10


def fetch_public_events(username: str, token: str) -> list[dict]:
    request = Request(
        f"https://api.github.com/users/{username}/events/public?per_page=100",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "recent-commits-readme-updater",
        },
    )
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def markdown_text(value: str) -> str:
    # Keep a commit's subject on one line and avoid breaking Markdown links.
    value = " ".join(value.split())
    value = re.sub(r"([\\`*_{}\[\]<>|])", r"\\\1", value)
    return value or "(no commit message)"


def recent_commits(events: list[dict], username: str) -> list[tuple[str, str, str, str]]:
    commits = []
    seen = set()

    for event in events:
        if event.get("type") != "PushEvent":
            continue
        repo = event.get("repo", {}).get("name", "")
        if not repo:
            continue
        created_at = event.get("created_at", "")
        try:
            date = datetime.fromisoformat(created_at.replace("Z", "+00:00")).strftime("%Y-%m-%d")
        except ValueError:
            date = "Date unavailable"

        for commit in event.get("payload", {}).get("commits", []):
            sha = commit.get("sha", "")
            if not sha or sha in seen or not commit.get("distinct", True):
                continue
            seen.add(sha)
            short_sha = sha[:7]
            commit_url = f"https://github.com/{repo}/commit/{sha}"
            repo_url = f"https://github.com/{repo}"
            subject = markdown_text(commit.get("message", "").splitlines()[0])
            line = (
                f"- **{date}** · [{repo}]({repo_url}) · "
                f"[{subject} ({short_sha})]({commit_url})"
            )
            commits.append((created_at, sha, line, username))

    commits.sort(key=lambda item: item[0], reverse=True)
    return commits[:MAX_COMMITS]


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

    try:
        events = fetch_public_events(username, token)
    except (HTTPError, URLError, TimeoutError) as error:
        print(f"Could not retrieve public GitHub events: {error}", file=sys.stderr)
        return 1

    commits = recent_commits(events, username)
    lines = [item[2] for item in commits]
    if not lines:
        lines = ["No recent public commits found."]
    update_readme(lines)
    print(f"Updated README with {len(commits)} recent public commit(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
