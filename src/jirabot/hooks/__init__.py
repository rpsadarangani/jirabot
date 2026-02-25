"""Git hook management — install, uninstall, and run hooks."""

from __future__ import annotations

import stat
from pathlib import Path

from jirabot.display import console
from jirabot.git import extract_ticket_ref, get_current_branch, get_git_root, is_git_repo

JIRABOT_MARKER = "# managed by jirabot"

POST_COMMIT_SCRIPT = f"""\
#!/usr/bin/env bash
set -euo pipefail
{JIRABOT_MARKER}
jirabot hooks run post-commit
"""

POST_CHECKOUT_SCRIPT = f"""\
#!/usr/bin/env bash
set -euo pipefail
{JIRABOT_MARKER}
# $3 is 1 for branch checkout, 0 for file checkout
if [ "$3" = "1" ]; then
    jirabot hooks run post-checkout
fi
"""


def _hooks_dir() -> Path:
    """Get the .git/hooks directory."""
    if not is_git_repo():
        raise SystemExit("Not a git repository")
    return Path(get_git_root()) / ".git" / "hooks"


def install_hooks() -> None:
    """Install post-commit and post-checkout hooks."""
    hooks_dir = _hooks_dir()
    hooks_dir.mkdir(parents=True, exist_ok=True)

    installed = []
    for name, script in [("post-commit", POST_COMMIT_SCRIPT), ("post-checkout", POST_CHECKOUT_SCRIPT)]:
        hook_path = hooks_dir / name
        if hook_path.exists():
            content = hook_path.read_text()
            if JIRABOT_MARKER in content:
                console.print(f"[dim]{name} already installed[/dim]")
                continue
            # Append to existing hook
            hook_path.write_text(content.rstrip() + "\n\n" + script)
        else:
            hook_path.write_text(script)

        # Make executable
        hook_path.chmod(hook_path.stat().st_mode | stat.S_IEXEC)
        installed.append(name)

    if installed:
        console.print(f"[green]Installed hooks:[/green] {', '.join(installed)}")
    else:
        console.print("[dim]All hooks already installed[/dim]")


def uninstall_hooks() -> None:
    """Remove jirabot hooks."""
    hooks_dir = _hooks_dir()
    removed = []

    for name in ("post-commit", "post-checkout"):
        hook_path = hooks_dir / name
        if not hook_path.exists():
            continue
        content = hook_path.read_text()
        if JIRABOT_MARKER not in content:
            continue

        # If the whole file is ours, delete it
        lines = content.strip().splitlines()
        non_jirabot_lines = [
            line for line in lines
            if JIRABOT_MARKER not in line
            and "jirabot hooks run" not in line
            and line not in ("#!/usr/bin/env bash", "set -euo pipefail", "")
            and not line.startswith("# $3")
            and not line.startswith("if [")
            and not line.startswith("fi")
        ]
        if not non_jirabot_lines:
            hook_path.unlink()
        else:
            # Remove just our section
            new_content = "\n".join(
                line for line in lines
                if JIRABOT_MARKER not in line and "jirabot hooks run" not in line
            )
            hook_path.write_text(new_content.strip() + "\n")
        removed.append(name)

    if removed:
        console.print(f"[green]Removed hooks:[/green] {', '.join(removed)}")
    else:
        console.print("[dim]No jirabot hooks found[/dim]")


def run_hook(hook_name: str) -> None:
    """Execute a hook handler. Called by git, not directly by users."""
    if hook_name == "post-commit":
        _handle_post_commit()
    elif hook_name == "post-checkout":
        _handle_post_checkout()
    else:
        console.print(f"[yellow]Unknown hook: {hook_name}[/yellow]")


def _handle_post_commit() -> None:
    """Post-commit: detect ticket ref in commit message, transition to In Progress."""
    from jirabot.config import get_jira_token, load_config
    from jirabot.git import run_git
    from jirabot.jira_client import JiraClient

    try:
        config = load_config()
        commit_msg = run_git("log", "-1", "--format=%s")

        # Try commit message first, then branch name
        ticket_ref = extract_ticket_ref(commit_msg)
        if not ticket_ref:
            branch = get_current_branch()
            ticket_ref = extract_ticket_ref(branch)

        if not ticket_ref:
            return  # No ticket ref found — silently skip

        token = get_jira_token()
        client = JiraClient(url=config.jira.url, email=config.jira.email, api_token=token)
        try:
            if client.transition_if_needed(ticket_ref, "In Progress"):
                console.print(f"[dim]jirabot: {ticket_ref} → In Progress[/dim]")
        except Exception:
            pass  # best-effort, don't block git
        finally:
            client.close()
    except Exception:
        pass  # never block a git commit


def _handle_post_checkout() -> None:
    """Post-checkout: detect ticket ref in new branch, transition to In Progress."""
    from jirabot.config import get_jira_token, load_config
    from jirabot.jira_client import JiraClient

    try:
        config = load_config()
        branch = get_current_branch()
        ticket_ref = extract_ticket_ref(branch)

        if not ticket_ref:
            return

        token = get_jira_token()
        client = JiraClient(url=config.jira.url, email=config.jira.email, api_token=token)
        try:
            if client.transition_if_needed(ticket_ref, "In Progress"):
                console.print(f"[dim]jirabot: {ticket_ref} → In Progress[/dim]")
        except Exception:
            pass
        finally:
            client.close()
    except Exception:
        pass
