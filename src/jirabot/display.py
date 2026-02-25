"""Rich console helpers — tables, spinners, confirmations."""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.console import Console
from rich.table import Table

if TYPE_CHECKING:
    from jirabot.models import TicketDraft

console = Console()


def show_ticket_preview(tickets: list[TicketDraft]) -> None:
    """Render a table of ticket drafts for user confirmation."""
    table = Table(title="Tickets to create", show_lines=True)
    table.add_column("#", style="dim", width=3)
    table.add_column("Type", width=8)
    table.add_column("Priority", width=8)
    table.add_column("Summary", min_width=30)
    table.add_column("Status", width=12)
    table.add_column("Labels", width=15)

    for i, t in enumerate(tickets, 1):
        table.add_row(
            str(i),
            t.issue_type,
            t.priority,
            t.summary,
            t.status_hint or "To Do",
            ", ".join(t.labels) if t.labels else "",
        )
    console.print(table)


def show_created_tickets(results: list[dict], jira_url: str) -> None:
    """Render a table of created ticket keys with clickable URLs."""
    table = Table(title="Created", show_lines=False)
    table.add_column("Key", style="bold cyan")
    table.add_column("URL")
    for r in results:
        key = r["key"]
        table.add_row(key, f"{jira_url}/browse/{key}")
    console.print(table)


def show_pr_sync_results(results: list[dict]) -> None:
    """Render PR→Jira sync results table."""
    table = Table(title="PR → Jira Sync Results", show_lines=True)
    table.add_column("PR", style="cyan", width=6)
    table.add_column("Title", min_width=25)
    table.add_column("Ticket", style="bold", width=12)
    table.add_column("Action", width=18)
    table.add_column("Status", width=15)

    for r in results:
        style = "green" if r["action"] == "transitioned" else "dim"
        table.add_row(
            f"#{r['pr_number']}",
            r["pr_title"][:40],
            r["ticket_key"],
            f"[{style}]{r['action']}[/{style}]",
            r["target_status"],
        )
    console.print(table)


def show_pr_ticket_link(
    pr_number: int, pr_url: str, ticket_key: str, jira_url: str
) -> None:
    """Show the link created between a PR and Jira ticket."""
    table = Table(title="PR ↔ Jira Linked", show_lines=False)
    table.add_column("Item", style="bold")
    table.add_column("Link")
    table.add_row("PR", f"#{pr_number} — {pr_url}")
    table.add_row("Jira", f"{ticket_key} — {jira_url}/browse/{ticket_key}")
    console.print(table)
