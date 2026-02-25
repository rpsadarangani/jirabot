"""Exception hierarchy for jirabot."""


class JirabotError(Exception):
    """Base exception."""


class ConfigError(JirabotError):
    """Missing or invalid configuration."""


class AuthError(JirabotError):
    """Jira or Claude authentication failure."""


class JiraAPIError(JirabotError):
    """Jira API returned an error."""

    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        super().__init__(f"Jira API error {status_code}: {detail}")


class AIParseError(JirabotError):
    """Claude returned unexpected output."""


class GitHubError(JirabotError):
    """GitHub CLI (gh) operation failed."""
