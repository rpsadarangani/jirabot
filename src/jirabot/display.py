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
