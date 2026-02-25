"""Pydantic models shared across AI, config, and Jira modules."""

from __future__ import annotations

from pydantic import BaseModel, Field


# --- Config models ---


class JiraConfig(BaseModel):
    url: str  # e.g. https://team.atlassian.net
    email: str
    project_key: str
    board_id: int | None = None


class DefaultsConfig(BaseModel):
    issue_type: str = "Task"
    priority: str = "Medium"


class ClaudeConfig(BaseModel):
    model: str = "claude-sonnet-4-20250514"


class AppConfig(BaseModel):
    jira: JiraConfig
    defaults: DefaultsConfig = DefaultsConfig()
    claude: ClaudeConfig = ClaudeConfig()


# --- AI output models ---


class TicketDraft(BaseModel):
    summary: str = Field(description="Concise ticket title, imperative mood, under 80 chars")
    description: str = Field(description="Detailed description of the work item, 2-3 sentences")
    issue_type: str = Field(description="Issue type: Task, Bug, Story, or Subtask")
    priority: str = Field(description="Priority: Highest, High, Medium, Low, Lowest")
    labels: list[str] = Field(default_factory=list, description="Relevant labels")
    status_hint: str | None = Field(
        None,
        description="Suggested status: To Do, In Progress, or Done",
    )


class ParseResult(BaseModel):
    tickets: list[TicketDraft]
    reasoning: str = Field(description="Brief explanation of how input was split into tickets")


# --- PR models ---


class PRTicketDraft(BaseModel):
    summary: str = Field(description="Jira ticket summary, imperative mood, under 80 chars")
    description: str = Field(description="Detailed ticket description derived from PR context")
    issue_type: str = Field(default="Story", description="Issue type: Task, Bug, Story")
    priority: str = Field(default="Medium", description="Priority: High, Medium, Low")
    labels: list[str] = Field(default_factory=list, description="Relevant labels")


class PRSummary(BaseModel):
    summary: str = Field(description="Concise 2-3 sentence summary of the PR changes")
    key_changes: list[str] = Field(description="Bullet points of key changes")
    impact: str = Field(description="Impact assessment: what does this change affect")
    review_status: str = Field(description="Current review/merge status in plain English")
