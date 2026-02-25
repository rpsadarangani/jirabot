"""Claude AI integration — structured output via Anthropic SDK."""

from __future__ import annotations

from typing import TYPE_CHECKING

import anthropic

from jirabot.exceptions import AIParseError, AuthError
from jirabot.models import PRSummary, PRTicketDraft, ParseResult

if TYPE_CHECKING:
    from jirabot.models import AppConfig

DUMP_SYSTEM_PROMPT = """You are a Jira ticket parser for a software engineering team.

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

STANDUP_SYSTEM_PROMPT = """You are a standup report generator for a software engineer.

Given git commits from the last 24 hours and optionally open Jira tickets,
generate a concise standup update.

Return structured data with:
- yesterday: list of what was accomplished (past tense, concise bullets)
- today: list of planned work items (based on open tickets and in-progress work)
- blockers: list of blockers (empty if none)
- ticket_updates: list of objects with ticket_key and comment for Jira updates
"""

RECONCILE_SYSTEM_PROMPT = """You are a work reconciliation assistant for a software engineer.

Given git commits from the past week AND existing Jira tickets, identify work
done in git that has NO corresponding Jira ticket.

Rules:
1. Match commits to existing tickets by ticket key refs (PROJ-123) in commit
   messages or by semantic similarity of the work described.
2. Group related commits into a single ticket (don't create one per commit).
3. Only return UNTRACKED work — skip anything that matches an existing ticket.
4. If all work is tracked, return an empty tickets list.
5. Set status_hint to "Done" since this is past work.

Project key: {project_key}
"""

# --- Shared tool schema for structured output ---

_PARSE_RESULT_TOOL = {
    "name": "create_tickets",
    "description": "Create structured Jira tickets from parsed input",
    "input_schema": ParseResult.model_json_schema(),
}

_STANDUP_TOOL = {
    "name": "standup_report",
    "description": "Generate a structured standup report",
    "input_schema": {
        "type": "object",
        "properties": {
            "yesterday": {
                "type": "array",
                "items": {"type": "string"},
                "description": "What was done yesterday",
            },
            "today": {
                "type": "array",
                "items": {"type": "string"},
                "description": "What is planned for today",
            },
            "blockers": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Any blockers",
            },
            "ticket_updates": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "ticket_key": {"type": "string"},
                        "comment": {"type": "string"},
                    },
                    "required": ["ticket_key", "comment"],
                },
                "description": "Jira ticket comments to post",
            },
        },
        "required": ["yesterday", "today", "blockers", "ticket_updates"],
    },
}


def _call_claude(
    system: str,
    user_message: str,
    tool: dict,
    api_key: str,
    model: str,
) -> dict:
    """Call Claude with a forced tool use and return the tool input dict."""
    client = anthropic.Anthropic(api_key=api_key)
    try:
        response = client.messages.create(
            model=model,
            max_tokens=4096,
            system=system,
            messages=[{"role": "user", "content": user_message}],
            tools=[tool],
            tool_choice={"type": "tool", "name": tool["name"]},
        )
    except anthropic.AuthenticationError:
        raise AuthError("Invalid ANTHROPIC_API_KEY. Run: jirabot init or check env var.")
    except anthropic.APIError as e:
        raise AIParseError(f"Claude API error: {e}")

    for block in response.content:
        if block.type == "tool_use" and block.name == tool["name"]:
            return block.input

    raise AIParseError("Claude did not return structured data")


def parse_brain_dump(
    text: str,
    config: AppConfig,
    api_key: str,
    model_override: str | None = None,
) -> ParseResult:
    """Parse natural language brain dump into structured ticket drafts."""
    system = DUMP_SYSTEM_PROMPT.format(
        project_key=config.jira.project_key,
        default_issue_type=config.defaults.issue_type,
    )
    model = model_override or config.claude.model
    data = _call_claude(system, text, _PARSE_RESULT_TOOL, api_key, model)
    try:
        return ParseResult.model_validate(data)
    except Exception as e:
        raise AIParseError(f"Failed to validate ticket data: {e}")


def generate_standup(
    commits_text: str,
    open_tickets_text: str,
    config: AppConfig,
    api_key: str,
) -> dict:
    """Generate standup report from git activity and open tickets."""
    prompt = (
        f"Git commits (last 24h):\n{commits_text}\n\n"
        f"Open Jira tickets:\n{open_tickets_text}"
    )
    return _call_claude(
        STANDUP_SYSTEM_PROMPT, prompt, _STANDUP_TOOL, api_key, config.claude.model
    )


def generate_reconciliation(
    commits_text: str,
    existing_tickets_text: str,
    config: AppConfig,
    api_key: str,
) -> ParseResult:
    """Identify untracked git work that needs Jira tickets."""
    system = RECONCILE_SYSTEM_PROMPT.format(project_key=config.jira.project_key)
    prompt = (
        f"Git commits (past 7 days):\n{commits_text}\n\n"
        f"Existing Jira tickets:\n{existing_tickets_text}"
    )
    data = _call_claude(system, prompt, _PARSE_RESULT_TOOL, api_key, config.claude.model)
    try:
        return ParseResult.model_validate(data)
    except Exception as e:
        raise AIParseError(f"Failed to validate reconciliation data: {e}")


# --- PR prompts ---

PR_TICKET_SYSTEM_PROMPT = """You are a Jira ticket generator for a software engineering team.

Given a GitHub Pull Request (title, body, and diff summary), create a single Jira ticket
that captures the work represented by this PR.

Rules:
1. summary: imperative mood, under 80 chars, captures the core work.
2. description: 2-4 sentences explaining what the PR does and why.
3. issue_type: infer from PR content:
   - Bug fix PRs → Bug
   - New feature PRs → Story
   - Refactoring/chore PRs → Task
4. priority: infer from PR context (default Medium).
5. labels: extract relevant technical labels (e.g., "api", "database", "auth").

Project key: {project_key}
"""

PR_SUMMARY_SYSTEM_PROMPT = """You are a technical writer summarizing a GitHub Pull Request for a Jira ticket comment.

Given PR details (title, body, diff stats, reviewer info, merge status), produce a concise,
informative summary suitable for posting as a Jira comment.

Rules:
1. summary: 2-3 sentences, high-level description of what the PR does.
2. key_changes: 3-5 bullet points of the most important changes.
3. impact: one sentence about what this change affects.
4. review_status: plain English description of the PR's current state.
"""

_PR_TICKET_TOOL = {
    "name": "create_pr_ticket",
    "description": "Create a Jira ticket from a GitHub PR",
    "input_schema": PRTicketDraft.model_json_schema(),
}

_PR_SUMMARY_TOOL = {
    "name": "summarize_pr",
    "description": "Generate a summary of a GitHub PR for Jira",
    "input_schema": PRSummary.model_json_schema(),
}


def generate_pr_ticket(
    pr_title: str,
    pr_body: str,
    diff_summary: str,
    config: AppConfig,
    api_key: str,
) -> PRTicketDraft:
    """Generate a Jira ticket draft from PR context."""
    system = PR_TICKET_SYSTEM_PROMPT.format(project_key=config.jira.project_key)
    prompt = f"PR Title: {pr_title}\n\nPR Body:\n{pr_body}\n\nDiff Summary:\n{diff_summary}"
    data = _call_claude(system, prompt, _PR_TICKET_TOOL, api_key, config.claude.model)
    try:
        return PRTicketDraft.model_validate(data)
    except Exception as e:
        raise AIParseError(f"Failed to validate PR ticket: {e}")


def generate_pr_summary(
    pr_title: str,
    pr_body: str,
    diff_summary: str,
    reviewers: list[str],
    comments_count: int,
    merge_status: str,
    config: AppConfig,
    api_key: str,
) -> PRSummary:
    """Generate a summary of a PR for posting to Jira."""
    prompt = (
        f"PR Title: {pr_title}\n\n"
        f"PR Body:\n{pr_body}\n\n"
        f"Diff Summary:\n{diff_summary}\n\n"
        f"Reviewers: {', '.join(reviewers) if reviewers else 'None'}\n"
        f"Comments: {comments_count}\n"
        f"Status: {merge_status}"
    )
    data = _call_claude(
        PR_SUMMARY_SYSTEM_PROMPT, prompt, _PR_SUMMARY_TOOL, api_key, config.claude.model
    )
    try:
        return PRSummary.model_validate(data)
    except Exception as e:
        raise AIParseError(f"Failed to validate PR summary: {e}")
