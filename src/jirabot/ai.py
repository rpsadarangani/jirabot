"""Claude AI integration — structured output for ticket parsing."""

from __future__ import annotations

from typing import TYPE_CHECKING

import anthropic

from jirabot.models import ParseResult

if TYPE_CHECKING:
    from jirabot.models import AppConfig

SYSTEM_PROMPT = """You are a Jira ticket parser for a software engineering team.

Given a natural-language brain dump from an engineer, extract discrete work items
and structure them as Jira tickets.

Rules:
1. Each distinct piece of work becomes one ticket.
2. Infer issue_type from context:
   - "bug", "fix", "broke", "broken", "regression" → Bug
   - "feature", "add", "build", "implement", "create" → Story
   - Everything else → Task
3. Infer priority from urgency cues:
   - "urgent", "critical", "ASAP", "blocker" → High or Highest
   - "eventually", "nice to have", "low priority" → Low
   - Default → Medium
4. Infer status_hint from tense:
   - Past tense ("fixed", "completed", "done", "finished") → Done
   - Present progressive ("working on", "started", "in progress") → In Progress
   - Future / imperative ("need to", "should", "todo", "plan to") → To Do
5. summary should be imperative mood, under 80 chars.
6. description should add context inferred from the input. 2-3 sentences.
7. Add relevant labels when obvious (e.g., "auth", "database", "api", "performance").

Project key: {project_key}
Default issue type: {default_issue_type}
"""


def parse_brain_dump(
    text: str,
    config: AppConfig,
    api_key: str,
    model_override: str | None = None,
) -> ParseResult:
    """Send brain dump text to Claude and get structured ticket drafts back."""
    client = anthropic.Anthropic(api_key=api_key)
    model = model_override or config.claude.model

    response = client.messages.create(
        model=model,
        max_tokens=2048,
        system=SYSTEM_PROMPT.format(
            project_key=config.jira.project_key,
            default_issue_type=config.defaults.issue_type,
        ),
        messages=[{"role": "user", "content": text}],
        tools=[
            {
                "name": "create_tickets",
                "description": "Create Jira tickets from parsed brain dump",
                "input_schema": ParseResult.model_json_schema(),
            }
        ],
        tool_choice={"type": "tool", "name": "create_tickets"},
    )

    # Extract tool use block
    for block in response.content:
        if block.type == "tool_use" and block.name == "create_tickets":
            return ParseResult.model_validate(block.input)

    raise RuntimeError("Claude did not return structured ticket data")
