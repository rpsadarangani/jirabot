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


# --- init ---


@app.command()
def init():
    """Interactive first-time setup."""
    from jirabot.config import save_config
    from jirabot.jira_client import JiraClient
    from jirabot.models import AppConfig, ClaudeConfig, DefaultsConfig, JiraConfig

    console.print("[bold]Jirabot Setup[/bold]\n")

    url = typer.prompt("Jira Cloud URL (e.g. https://team.atlassian.net)")
    email = typer.prompt("Jira email")
    project_key = typer.prompt("Default project key (e.g. PROJ)")

    # Validate credentials
    from jirabot.config import get_jira_token

    token = get_jira_token()
    with console.status("Validating Jira credentials..."):
        client = JiraClient(url=url, email=email, api_token=token)
        try:
            user = client.validate_credentials()
            console.print(f"[green]Authenticated as:[/green] {user['displayName']}")
        except Exception as e:
            console.print(f"[red]Auth failed:[/red] {e}")
            raise typer.Exit(1)
        finally:
            client.close()

    # Choose Claude model
    model = typer.prompt("Claude model", default="claude-sonnet-4-20250514")

    config = AppConfig(
        jira=JiraConfig(url=url, email=email, project_key=project_key),
        defaults=DefaultsConfig(),
        claude=ClaudeConfig(model=model),
    )
    save_config(config)
    console.print("[green]Config saved![/green] Run [bold]jirabot dump[/bold] to create tickets.")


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
        except Exception as e:
            console.print(f"[red]Claude error:[/red] {e}")
            raise typer.Exit(1)

    if not result.tickets:
        console.print("[yellow]No tickets parsed from input.[/yellow]")
        raise typer.Exit(0)

    # Preview
    show_ticket_preview(result.tickets)
    console.print(f"\n[dim]Reasoning: {result.reasoning}[/dim]\n")

    if dry_run:
        console.print("[dim]Dry run — no tickets created.[/dim]")
        raise typer.Exit(0)

    # Confirm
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

        # Transition tickets with status hints
        for draft, ticket in zip(result.tickets, created):
            if draft.status_hint and draft.status_hint.lower() != "to do":
                try:
                    client.transition_if_needed(ticket["key"], draft.status_hint)
                except Exception:
                    pass  # best-effort transition
    except Exception as e:
        console.print(f"[red]Jira error:[/red] {e}")
        raise typer.Exit(1)
    finally:
        client.close()
