"""Git operations via subprocess — no external deps."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass


@dataclass
class GitCommit:
    sha: str
    message: str
    author: str
    timestamp: str


def run_git(*args: str) -> str:
    """Run a git command and return stripped stdout."""
    result = subprocess.run(
        ["git", *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def is_git_repo() -> bool:
    """Check if current directory is inside a git repo."""
    try:
        run_git("rev-parse", "--git-dir")
        return True
    except subprocess.CalledProcessError:
        return False


def get_git_root() -> str:
    """Get the root directory of the current git repo."""
    return run_git("rev-parse", "--show-toplevel")


def get_current_branch() -> str:
    """Get the current branch name."""
    return run_git("rev-parse", "--abbrev-ref", "HEAD")


def get_recent_commits(
    since: str = "24 hours ago", max_count: int = 50
) -> list[GitCommit]:
    """Get recent commits from git log."""
    try:
        log = run_git(
            "log",
            f"--since={since}",
            f"--max-count={max_count}",
            "--format=%H|%s|%an|%aI",
        )
    except subprocess.CalledProcessError:
        return []
    if not log:
        return []
    commits = []
    for line in log.splitlines():
        parts = line.split("|", 3)
        if len(parts) == 4:
            commits.append(
                GitCommit(sha=parts[0], message=parts[1], author=parts[2], timestamp=parts[3])
            )
    return commits


def extract_ticket_ref(text: str) -> str | None:
    """Extract PROJ-123 pattern from branch name or commit message."""
    match = re.search(r"[A-Z]+-\d+", text)
    return match.group(0) if match else None
