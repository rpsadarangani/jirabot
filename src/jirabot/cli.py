"""Jirabot CLI — Typer app with all commands."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from jirabot.display import console

app = typer.Typer(
    name="jirabot",
    help="Brain-dump to Jira tickets, powered by Claude.",
    no_args_is_help=True,
)

# --- config subcommand group ---

config_app = typer.Typer(help="Configuration management")
app.add_typer(config_app, name="config")


@config_app.command("show")
def config_show():
    """Print current configuration."""
    from jirabot.config import CONFIG_FILE, load_config

    cfg = load_config()
    console.print(f"[dim]Config file:[/dim] {CONFIG_FILE}")
    console.print_json(cfg.model_dump_json(indent=2))


# --- hooks subcommand group ---

hooks_app = typer.Typer(help="Git hook management")
app.add_typer(hooks_app, name="hooks")


@hooks_app.command("install")
def hooks_install():
    """Install git hooks in the current repo."""
    from jirabot.hooks import install_hooks

    install_hooks()


@hooks_app.command("uninstall")
def hooks_uninstall():
    """Remove jirabot git hooks from the current repo."""
    from jirabot.hooks import uninstall_hooks

    uninstall_hooks()


@hooks_app.command("run")
def hooks_run(
    hook_name: str = typer.Argument(help="Hook to run: post-commit or post-checkout"),
):
    """Run a hook handler (called by git, not by users)."""
    from jirabot.hooks import run_hook

    run_hook(hook_name)


# --- init ---


@app.command()
def init():
    """Interactive first-time setup."""
    import anthropic

    from jirabot.config import save_config, save_credentials
    from jirabot.jira_client import JiraClient
    from jirabot.models import AppConfig, ClaudeConfig, DefaultsConfig, JiraConfig

    console.print("[bold]Jirabot Setup[/bold]\n")

    # --- Jira config ---
    url = typer.prompt("Jira Cloud URL (e.g. https://team.atlassian.net)")
    email = typer.prompt("Jira email")
    project_key = typer.prompt("Default project key (e.g. PROJ)")

    # --- Credentials ---
    jira_token = typer.prompt("Jira API token", hide_input=True)
    anthropic_key = typer.prompt("Anthropic API key", hide_input=True)
    model = typer.prompt("Claude model", default="claude-sonnet-4-20250514")

    # --- Test Jira connectivity ---
    console.print()
    with console.status("Testing Jira connection..."):
        client = JiraClient(url=url, email=email, api_token=jira_token)
        try:
            user = client.validate_credentials()
            console.print(f"[green]Jira OK[/green] — authenticated as {user['displayName']}")
        except Exception as e:
            console.print(f"[red]Jira FAILED[/red] — {e}")
            raise typer.Exit(1)
        finally:
            client.close()

    # --- Test Claude connectivity ---
    with console.status("Testing Claude connection..."):
        try:
            claude = anthropic.Anthropic(api_key=anthropic_key)
            claude.messages.create(
                model=model,
                max_tokens=16,
                messages=[{"role": "user", "content": "Reply with: ok"}],
            )
            console.print(f"[green]Claude OK[/green] — model {model} responded")
        except anthropic.AuthenticationError:
            console.print("[red]Claude FAILED[/red] — invalid API key")
            raise typer.Exit(1)
        except Exception as e:
            console.print(f"[red]Claude FAILED[/red] — {e}")
            raise typer.Exit(1)

    # --- Save everything ---
    save_credentials(anthropic_key, jira_token)
    console.print("[green]Credentials saved[/green] to ~/.jirabot/credentials.json")

    config = AppConfig(
        jira=JiraConfig(url=url, email=email, project_key=project_key),
        defaults=DefaultsConfig(),
        claude=ClaudeConfig(model=model),
    )
    save_config(config)
    console.print("[green]Config saved[/green] to ~/.jirabot/config.yaml")
    console.print("\nRun [bold]jirabot dump \"your text\"[/bold] to create tickets.")


# --- dump ---


@app.command()
def dump(
    text: Optional[str] = typer.Argument(None, help="Natural language brain dump"),
    file: Optional[Path] = typer.Option(None, "--file", "-f", help="Read input from file"),
    dry_run: bool = typer.Option(False, "--dry-run", "-n", help="Parse only, skip Jira"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt"),
    model: Optional[str] = typer.Option(None, "--model", "-m", help="Override Claude model"),
):
    """Parse natural language into Jira tickets."""
    from jirabot.ai import parse_brain_dump
    from jirabot.config import get_anthropic_key, get_jira_token, load_config
    from jirabot.display import show_created_tickets, show_ticket_preview
    from jirabot.exceptions import AIParseError, AuthError, JiraAPIError
    from jirabot.jira_client import JiraClient

    # Resolve input
    if file:
        if not file.exists():
            console.print(f"[red]File not found:[/red] {file}")
            raise typer.Exit(1)
        input_text = file.read_text().strip()
    elif text:
        input_text = text
    else:
        console.print("[red]Provide text as argument or --file[/red]")
        raise typer.Exit(1)

    if not input_text:
        console.print("[red]Empty input[/red]")
        raise typer.Exit(1)

    config = load_config()
    api_key = get_anthropic_key()

    # Parse with Claude
    with console.status("Parsing with Claude..."):
        try:
            result = parse_brain_dump(input_text, config, api_key, model_override=model)
        except (AuthError, AIParseError) as e:
            console.print(f"[red]Error:[/red] {e}")
            raise typer.Exit(1)

    if not result.tickets:
        console.print("[yellow]No tickets parsed from input.[/yellow]")
        raise typer.Exit(0)

    show_ticket_preview(result.tickets)
    console.print(f"\n[dim]Reasoning: {result.reasoning}[/dim]\n")

    if dry_run:
        console.print("[dim]Dry run — no tickets created.[/dim]")
        raise typer.Exit(0)

    if not yes:
        if not typer.confirm(f"Create {len(result.tickets)} ticket(s) in {config.jira.project_key}?"):
            console.print("[dim]Cancelled.[/dim]")
            raise typer.Exit(0)

    # Create in Jira
    token = get_jira_token()
    client = JiraClient(url=config.jira.url, email=config.jira.email, api_token=token)
    try:
        with console.status("Creating tickets in Jira..."):
            created = client.create_issues_parallel(config.jira.project_key, result.tickets)

        show_created_tickets(created, config.jira.url)

        # Transition tickets with status hints (best-effort)
        for draft, ticket in zip(result.tickets, created):
            if draft.status_hint and draft.status_hint.lower() != "to do":
                try:
                    if client.transition_if_needed(ticket["key"], draft.status_hint):
                        console.print(f"[dim]{ticket['key']} → {draft.status_hint}[/dim]")
                except Exception:
                    pass
    except (AuthError, JiraAPIError) as e:
        console.print(f"[red]Jira error:[/red] {e}")
        raise typer.Exit(1)
    finally:
        client.close()


# --- standup ---


@app.command()
def standup(
    since: str = typer.Option("24 hours ago", "--since", "-s", help="Git log since (e.g. '2 days ago')"),
    post: bool = typer.Option(False, "--post", "-p", help="Post comments to Jira tickets"),
):
    """Generate standup report from recent git activity."""
    from jirabot.ai import generate_standup
    from jirabot.config import get_anthropic_key, get_jira_token, load_config
    from jirabot.git import get_recent_commits, is_git_repo
    from jirabot.jira_client import JiraClient

    if not is_git_repo():
        console.print("[red]Not a git repository[/red]")
        raise typer.Exit(1)

    config = load_config()
    api_key = get_anthropic_key()

    # Gather git commits
    commits = get_recent_commits(since=since)
    if not commits:
        console.print("[yellow]No commits found in that time range.[/yellow]")
        raise typer.Exit(0)

    commits_text = "\n".join(
        f"- {c.message} ({c.timestamp[:10]})" for c in commits
    )

    # Gather open Jira tickets
    open_tickets_text = "None found"
    try:
        token = get_jira_token()
        client = JiraClient(url=config.jira.url, email=config.jira.email, api_token=token)
        issues = client.search_jql(
            f"project = {config.jira.project_key} AND assignee = currentUser() AND status != Done",
            max_results=20,
        )
        if issues:
            open_tickets_text = "\n".join(
                f"- {i['key']}: {i['fields']['summary']} [{i['fields']['status']['name']}]"
                for i in issues
            )
        client.close()
    except Exception:
        pass  # best-effort — standup still works without Jira

    # Generate standup via Claude
    with console.status("Generating standup with Claude..."):
        report = generate_standup(commits_text, open_tickets_text, config, api_key)

    # Display report
    console.print("\n[bold]Standup Report[/bold]\n")

    console.print("[bold cyan]Yesterday:[/bold cyan]")
    for item in report.get("yesterday", []):
        console.print(f"  - {item}")

    console.print("\n[bold cyan]Today:[/bold cyan]")
    for item in report.get("today", []):
        console.print(f"  - {item}")

    blockers = report.get("blockers", [])
    if blockers:
        console.print("\n[bold red]Blockers:[/bold red]")
        for item in blockers:
            console.print(f"  - {item}")
    else:
        console.print("\n[bold green]No blockers[/bold green]")

    # Post comments to Jira
    ticket_updates = report.get("ticket_updates", [])
    if ticket_updates and post:
        token = get_jira_token()
        client = JiraClient(url=config.jira.url, email=config.jira.email, api_token=token)
        console.print("\n[dim]Posting updates to Jira...[/dim]")
        for update in ticket_updates:
            try:
                client.add_comment(update["ticket_key"], update["comment"])
                console.print(f"  [green]Commented on {update['ticket_key']}[/green]")
            except Exception as e:
                console.print(f"  [yellow]Failed to comment on {update['ticket_key']}: {e}[/yellow]")
        client.close()
    elif ticket_updates:
        console.print("\n[dim]Suggested ticket updates (use --post to apply):[/dim]")
        for update in ticket_updates:
            console.print(f"  {update['ticket_key']}: {update['comment']}")


# --- reconcile ---


@app.command()
def reconcile(
    days: int = typer.Option(7, "--days", "-d", help="Look back N days"),
    dry_run: bool = typer.Option(False, "--dry-run", "-n", help="Show gaps only, skip Jira"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt"),
):
    """Find untracked git work and create missing Jira tickets."""
    from jirabot.ai import generate_reconciliation
    from jirabot.config import get_anthropic_key, get_jira_token, load_config
    from jirabot.display import show_created_tickets, show_ticket_preview
    from jirabot.git import get_recent_commits, is_git_repo
    from jirabot.jira_client import JiraClient

    if not is_git_repo():
        console.print("[red]Not a git repository[/red]")
        raise typer.Exit(1)

    config = load_config()
    api_key = get_anthropic_key()

    # Gather git commits
    commits = get_recent_commits(since=f"{days} days ago", max_count=200)
    if not commits:
        console.print("[yellow]No commits found in that time range.[/yellow]")
        raise typer.Exit(0)

    commits_text = "\n".join(
        f"- [{c.sha[:7]}] {c.message} ({c.timestamp[:10]})" for c in commits
    )
    console.print(f"[dim]Found {len(commits)} commits in the last {days} days[/dim]")

    # Gather existing Jira tickets
    existing_tickets_text = "None found"
    try:
        token = get_jira_token()
        client = JiraClient(url=config.jira.url, email=config.jira.email, api_token=token)
        issues = client.search_jql(
            f"project = {config.jira.project_key} AND created >= -{days}d",
            max_results=100,
        )
        if issues:
            existing_tickets_text = "\n".join(
                f"- {i['key']}: {i['fields']['summary']} [{i['fields']['status']['name']}]"
                for i in issues
            )
            console.print(f"[dim]Found {len(issues)} existing Jira tickets[/dim]")
        client.close()
    except Exception:
        console.print("[yellow]Could not fetch Jira tickets — reconciling against git only[/yellow]")

    # Reconcile via Claude
    with console.status("Analyzing gaps with Claude..."):
        result = generate_reconciliation(commits_text, existing_tickets_text, config, api_key)

    if not result.tickets:
        console.print("[green]All git work is tracked in Jira![/green]")
        raise typer.Exit(0)

    console.print(f"\n[bold]Found {len(result.tickets)} untracked work item(s)[/bold]\n")
    show_ticket_preview(result.tickets)
    console.print(f"\n[dim]Reasoning: {result.reasoning}[/dim]\n")

    if dry_run:
        console.print("[dim]Dry run — no tickets created.[/dim]")
        raise typer.Exit(0)

    if not yes:
        if not typer.confirm(f"Create {len(result.tickets)} ticket(s) in {config.jira.project_key}?"):
            console.print("[dim]Cancelled.[/dim]")
            raise typer.Exit(0)

    token = get_jira_token()
    client = JiraClient(url=config.jira.url, email=config.jira.email, api_token=token)
    try:
        with console.status("Creating tickets in Jira..."):
            created = client.create_issues_parallel(config.jira.project_key, result.tickets)
        show_created_tickets(created, config.jira.url)
    except Exception as e:
        console.print(f"[red]Jira error:[/red] {e}")
        raise typer.Exit(1)
    finally:
        client.close()


# --- pr subcommand group ---

pr_app = typer.Typer(help="GitHub PR ↔ Jira integration")
app.add_typer(pr_app, name="pr")


@pr_app.command("link")
def pr_link(
    dry_run: bool = typer.Option(False, "--dry-run", "-n", help="Show ticket draft, skip Jira"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
):
    """Create a Jira ticket from the current PR and link them."""
    from jirabot.ai import generate_pr_ticket
    from jirabot.config import get_anthropic_key, get_jira_token, load_config
    from jirabot.display import show_pr_ticket_link, show_ticket_preview
    from jirabot.exceptions import GitHubError
    from jirabot.git import is_git_repo
    from jirabot.github import (
        add_pr_comment,
        extract_ticket_from_pr,
        get_current_pr,
        get_pr_diff_summary,
        update_pr_body,
        update_pr_title,
    )
    from jirabot.jira_client import JiraClient
    from jirabot.models import TicketDraft

    if not is_git_repo():
        console.print("[red]Not a git repository[/red]")
        raise typer.Exit(1)

    with console.status("Fetching PR from GitHub..."):
        try:
            pr = get_current_pr()
        except GitHubError as e:
            console.print(f"[red]No PR found for current branch:[/red] {e}")
            console.print("[dim]Hint: create a PR first with 'jirabot pr create' or 'gh pr create'[/dim]")
            raise typer.Exit(1)

    existing_ref = extract_ticket_from_pr(pr)
    if existing_ref:
        console.print(f"[yellow]PR already linked to {existing_ref}[/yellow]")
        raise typer.Exit(0)

    config = load_config()
    api_key = get_anthropic_key()

    with console.status("Generating Jira ticket from PR with Claude..."):
        diff_summary = get_pr_diff_summary()
        draft = generate_pr_ticket(pr.title, pr.body, diff_summary, config, api_key)

    ticket_draft = TicketDraft(
        summary=draft.summary,
        description=draft.description,
        issue_type=draft.issue_type,
        priority=draft.priority,
        labels=draft.labels,
    )
    show_ticket_preview([ticket_draft])

    if dry_run:
        console.print("[dim]Dry run — no ticket created.[/dim]")
        raise typer.Exit(0)

    if not yes and not typer.confirm("Create ticket and link to PR?"):
        console.print("[dim]Cancelled.[/dim]")
        raise typer.Exit(0)

    token = get_jira_token()
    client = JiraClient(url=config.jira.url, email=config.jira.email, api_token=token)
    try:
        with console.status("Creating Jira ticket..."):
            created = client.create_issue(config.jira.project_key, ticket_draft)
        ticket_key = created["key"]

        update_pr_title(pr.number, f"[{ticket_key}] {pr.title}")
        body_prefix = f"**Jira:** [{ticket_key}]({config.jira.url}/browse/{ticket_key})\n\n---\n\n"
        update_pr_body(pr.number, body_prefix + (pr.body or ""))
        add_pr_comment(pr.number, f"Jira ticket created: [{ticket_key}]({config.jira.url}/browse/{ticket_key})")

        show_pr_ticket_link(pr.number, pr.url, ticket_key, config.jira.url)
    finally:
        client.close()


@pr_app.command("sync")
def pr_sync(
    dry_run: bool = typer.Option(False, "--dry-run", "-n", help="Show what would be synced"),
):
    """Sync PR statuses to linked Jira tickets."""
    from jirabot.config import get_jira_token, load_config
    from jirabot.display import show_pr_sync_results
    from jirabot.exceptions import GitHubError
    from jirabot.git import extract_ticket_ref, is_git_repo
    from jirabot.github import list_repo_prs
    from jirabot.jira_client import JiraClient

    if not is_git_repo():
        console.print("[red]Not a git repository[/red]")
        raise typer.Exit(1)

    config = load_config()

    with console.status("Fetching PRs from GitHub..."):
        try:
            prs = list_repo_prs()
        except GitHubError as e:
            console.print(f"[red]GitHub error:[/red] {e}")
            raise typer.Exit(1)

    if not prs:
        console.print("[yellow]No PRs found in this repo.[/yellow]")
        raise typer.Exit(0)

    # Find PRs with ticket refs
    linked = []
    for pr in prs:
        ref = extract_ticket_ref(pr.title) or extract_ticket_ref(pr.branch)
        if ref:
            linked.append((pr, ref))

    if not linked:
        console.print("[yellow]No PRs with Jira ticket references found.[/yellow]")
        raise typer.Exit(0)

    console.print(f"[dim]Found {len(linked)} PR(s) linked to Jira tickets[/dim]")

    results = []
    for pr, ticket_key in linked:
        if pr.merged:
            target = "Done"
        elif pr.state == "OPEN":
            target = "In Progress"
        elif pr.state == "CLOSED" and not pr.merged:
            results.append({
                "pr_number": pr.number, "pr_title": pr.title, "ticket_key": ticket_key,
                "action": "skipped", "target_status": "N/A",
            })
            continue
        else:
            continue

        results.append({
            "pr_number": pr.number, "pr_title": pr.title, "ticket_key": ticket_key,
            "action": "pending", "target_status": target,
        })

    if dry_run:
        show_pr_sync_results(results)
        console.print("[dim]Dry run — no transitions applied.[/dim]")
        raise typer.Exit(0)

    token = get_jira_token()
    client = JiraClient(url=config.jira.url, email=config.jira.email, api_token=token)
    try:
        for r in results:
            if r["action"] == "skipped":
                continue
            try:
                if client.transition_if_needed(r["ticket_key"], r["target_status"]):
                    r["action"] = "transitioned"
                else:
                    r["action"] = "already_correct"
            except Exception as e:
                r["action"] = f"failed: {str(e)[:40]}"
    finally:
        client.close()

    show_pr_sync_results(results)


@pr_app.command("summary")
def pr_summary(
    number: Optional[int] = typer.Argument(None, help="PR number (defaults to current branch)"),
    dry_run: bool = typer.Option(False, "--dry-run", "-n", help="Show summary, skip Jira"),
):
    """Post an AI-generated PR summary to the linked Jira ticket."""
    from jirabot.ai import generate_pr_summary
    from jirabot.config import get_anthropic_key, get_jira_token, load_config
    from jirabot.exceptions import GitHubError
    from jirabot.git import is_git_repo
    from jirabot.github import extract_ticket_from_pr, get_current_pr, get_pr_by_number, get_pr_diff_summary
    from jirabot.jira_client import JiraClient

    if not is_git_repo():
        console.print("[red]Not a git repository[/red]")
        raise typer.Exit(1)

    with console.status("Fetching PR..."):
        try:
            pr = get_pr_by_number(number) if number else get_current_pr()
            diff = get_pr_diff_summary(number)
        except GitHubError as e:
            console.print(f"[red]GitHub error:[/red] {e}")
            raise typer.Exit(1)

    ticket_key = extract_ticket_from_pr(pr)
    if not ticket_key:
        console.print("[red]No Jira ticket reference found in PR title, branch, or body.[/red]")
        console.print("[dim]Hint: run 'jirabot pr link' first.[/dim]")
        raise typer.Exit(1)

    console.print(f"[dim]PR #{pr.number} linked to {ticket_key}[/dim]")

    config = load_config()
    api_key = get_anthropic_key()
    merge_status = "merged" if pr.merged else ("draft" if pr.is_draft else pr.state.lower())

    with console.status("Generating summary with Claude..."):
        summary = generate_pr_summary(
            pr.title, pr.body, diff, pr.reviewers,
            pr.comments_count, merge_status, config, api_key,
        )

    console.print(f"\n[bold]PR Summary for {ticket_key}[/bold]\n")
    console.print(summary.summary)
    console.print("\n[bold cyan]Key Changes:[/bold cyan]")
    for change in summary.key_changes:
        console.print(f"  - {change}")
    console.print(f"\n[bold cyan]Impact:[/bold cyan] {summary.impact}")
    console.print(f"[bold cyan]Status:[/bold cyan] {summary.review_status}")

    if dry_run:
        console.print("\n[dim]Dry run — no Jira comment posted.[/dim]")
        raise typer.Exit(0)

    comment_text = (
        f"PR Summary (#{pr.number}):\n\n"
        f"{summary.summary}\n\n"
        f"Key Changes:\n" + "\n".join(f"- {c}" for c in summary.key_changes) + "\n\n"
        f"Impact: {summary.impact}\n"
        f"Review Status: {summary.review_status}\n\n"
        f"PR: {pr.url}"
    )
    token = get_jira_token()
    client = JiraClient(url=config.jira.url, email=config.jira.email, api_token=token)
    try:
        client.add_comment(ticket_key, comment_text)
        console.print(f"\n[green]Summary posted to {ticket_key}[/green]")
    finally:
        client.close()


@pr_app.command("create")
def pr_create(
    base: Optional[str] = typer.Option(None, "--base", "-b", help="Base branch"),
    draft: bool = typer.Option(False, "--draft", "-d", help="Create as draft PR"),
    dry_run: bool = typer.Option(False, "--dry-run", "-n", help="Show what would be created"),
):
    """Create a PR with auto-linked Jira ticket context."""
    from jirabot.config import get_jira_token, load_config
    from jirabot.git import extract_ticket_ref, get_current_branch, is_git_repo
    from jirabot.github import create_pr as gh_create_pr
    from jirabot.jira_client import JiraClient

    if not is_git_repo():
        console.print("[red]Not a git repository[/red]")
        raise typer.Exit(1)

    config = load_config()
    branch = get_current_branch()

    ticket_key = extract_ticket_ref(branch)
    if not ticket_key:
        console.print("[red]No Jira ticket ref found in branch name.[/red]")
        console.print("[dim]Expected format: feature/PROJ-123-description[/dim]")
        raise typer.Exit(1)

    token = get_jira_token()
    client = JiraClient(url=config.jira.url, email=config.jira.email, api_token=token)
    try:
        issues = client.search_jql(f"key = {ticket_key}", max_results=1)
        if not issues:
            console.print(f"[red]Jira ticket {ticket_key} not found.[/red]")
            raise typer.Exit(1)

        issue = issues[0]
        jira_summary = issue["fields"]["summary"]
        desc_field = issue["fields"].get("description")
        if desc_field and isinstance(desc_field, dict):
            jira_description = JiraClient.from_adf(desc_field)
        elif isinstance(desc_field, str):
            jira_description = desc_field
        else:
            jira_description = ""

        pr_title = f"[{ticket_key}] {jira_summary}"
        pr_body = (
            f"**Jira:** [{ticket_key}]({config.jira.url}/browse/{ticket_key})\n\n"
            f"## Summary\n\n{jira_description or jira_summary}\n"
        )

        console.print("[bold]PR Preview[/bold]")
        console.print(f"  Title: {pr_title}")
        console.print(f"  Base:  {base or '(repo default)'}")
        console.print(f"  Draft: {draft}")
        console.print(f"\n{pr_body}")

        if dry_run:
            console.print("[dim]Dry run — no PR created.[/dim]")
            raise typer.Exit(0)

        with console.status("Creating PR..."):
            pr = gh_create_pr(pr_title, pr_body, base=base, draft=draft)

        console.print(f"\n[green]PR created:[/green] {pr.url}")

        try:
            client.add_comment(ticket_key, f"Pull Request opened: {pr.url}")
            console.print(f"[dim]Linked PR to {ticket_key} in Jira[/dim]")
        except Exception as e:
            console.print(f"[yellow]Warning: could not comment on Jira: {e}[/yellow]")
    finally:
        client.close()
