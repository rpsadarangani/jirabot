"""GitHub operations via `gh` CLI subprocess — no external deps."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field

from jirabot.exceptions import GitHubError


def run_gh(*args: str) -> str:
    """Run a gh CLI command and return stripped stdout."""
    result = subprocess.run(
        ["gh", *args],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise GitHubError(result.stderr.strip() or f"gh command failed: {' '.join(args)}")
    return result.stdout.strip()


def run_gh_json(*args: str) -> dict | list:
    """Run a gh CLI command and parse JSON output."""
    raw = run_gh(*args)
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise GitHubError(f"Failed to parse gh JSON output: {e}")


# --- Dataclasses ---


@dataclass
class PullRequest:
    number: int
    title: str
    body: str
    state: str  # OPEN, CLOSED, MERGED
    branch: str
    base_branch: str
    url: str
    is_draft: bool
    merged: bool
    additions: int = 0
    deletions: int = 0
    changed_files: int = 0
    reviewers: list[str] = field(default_factory=list)
    comments_count: int = 0


@dataclass
class PRListItem:
    number: int
    title: str
    state: str
    branch: str
    merged: bool
    url: str


# --- PR operations ---

_PR_FIELDS = (
    "number,title,body,state,headRefName,baseRefName,url,"
    "isDraft,mergedAt,additions,deletions,changedFiles,reviewRequests,comments"
)


def _parse_pr(data: dict) -> PullRequest:
    """Parse gh JSON into PullRequest dataclass."""
    reviewers = []
    for req in data.get("reviewRequests", []):
        if isinstance(req, dict):
            name = req.get("login") or req.get("name", "")
            if name:
                reviewers.append(name)

    return PullRequest(
        number=data["number"],
        title=data["title"],
        body=data.get("body") or "",
        state=data["state"],
        branch=data["headRefName"],
        base_branch=data["baseRefName"],
        url=data["url"],
        is_draft=data.get("isDraft", False),
        merged=data.get("mergedAt") is not None,
        additions=data.get("additions", 0),
        deletions=data.get("deletions", 0),
        changed_files=data.get("changedFiles", 0),
        reviewers=reviewers,
        comments_count=len(data.get("comments", [])),
    )


def get_current_pr() -> PullRequest:
    """Get PR for the current branch."""
    data = run_gh_json("pr", "view", "--json", _PR_FIELDS)
    return _parse_pr(data)


def get_pr_by_number(number: int) -> PullRequest:
    """Get PR by number."""
    data = run_gh_json("pr", "view", str(number), "--json", _PR_FIELDS)
    return _parse_pr(data)


def get_pr_diff_summary(number: int | None = None) -> str:
    """Get diff stat for a PR. Uses current branch PR if number is None."""
    args = ["pr", "diff", "--stat"]
    if number is not None:
        args.insert(2, str(number))
    return run_gh(*args)


def list_repo_prs(state: str = "all", limit: int = 100) -> list[PRListItem]:
    """List PRs in the repo."""
    fields = "number,title,state,headRefName,mergedAt,url"
    data = run_gh_json(
        "pr", "list", "--state", state, "--limit", str(limit), "--json", fields
    )
    return [
        PRListItem(
            number=d["number"],
            title=d["title"],
            state=d["state"],
            branch=d["headRefName"],
            merged=d.get("mergedAt") is not None,
            url=d["url"],
        )
        for d in data
    ]


def update_pr_title(number: int, title: str) -> None:
    """Update PR title."""
    run_gh("pr", "edit", str(number), "--title", title)


def update_pr_body(number: int, body: str) -> None:
    """Update PR body."""
    run_gh("pr", "edit", str(number), "--body", body)


def add_pr_comment(number: int, body: str) -> None:
    """Add a comment to a PR."""
    run_gh("pr", "comment", str(number), "--body", body)


def create_pr(
    title: str, body: str, base: str | None = None, draft: bool = False
) -> PullRequest:
    """Create a new PR and return it."""
    cmd = ["pr", "create", "--title", title, "--body", body]
    if base:
        cmd.extend(["--base", base])
    if draft:
        cmd.append("--draft")
    run_gh(*cmd)
    # Fetch full PR data after creation
    return get_current_pr()


def extract_ticket_from_pr(pr: PullRequest) -> str | None:
    """Extract PROJ-123 from PR title, branch, or body."""
    from jirabot.git import extract_ticket_ref

    for source in (pr.title, pr.branch, pr.body):
        ref = extract_ticket_ref(source)
        if ref:
            return ref
    return None
