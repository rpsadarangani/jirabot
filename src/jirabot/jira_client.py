"""Thin httpx wrapper for Jira Cloud REST API v3."""

from __future__ import annotations

import time
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING

import httpx

from jirabot.exceptions import AuthError, JiraAPIError

if TYPE_CHECKING:
    from jirabot.models import TicketDraft


def _raise_for_jira(resp: httpx.Response) -> None:
    """Raise JiraAPIError with useful detail on failure."""
    if resp.is_success:
        return
    try:
        body = resp.json()
        errors = body.get("errorMessages", [])
        field_errors = body.get("errors", {})
        detail = "; ".join(errors) if errors else str(field_errors)
    except Exception:
        detail = resp.text[:300]

    if resp.status_code == 401:
        raise AuthError("Invalid Jira credentials. Check JIRA_API_TOKEN and email.")
    if resp.status_code == 403:
        raise AuthError("Jira permission denied. Check API token scopes.")
    raise JiraAPIError(resp.status_code, detail)


def _retry_request(fn, max_attempts: int = 3, backoff: float = 1.0):
    """Retry on transient HTTP errors (429, 502, 503)."""
    for attempt in range(max_attempts):
        try:
            return fn()
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (429, 502, 503) and attempt < max_attempts - 1:
                time.sleep(backoff * (attempt + 1))
                continue
            raise


class JiraClient:
    def __init__(self, url: str, email: str, api_token: str):
        credentials = b64encode(f"{email}:{api_token}".encode()).decode()
        self._base_url = url.rstrip("/")
        self._client = httpx.Client(
            base_url=f"{self._base_url}/rest/api/3",
            headers={
                "Authorization": f"Basic {credentials}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            timeout=30.0,
        )

    @property
    def base_url(self) -> str:
        return self._base_url

    def validate_credentials(self) -> dict:
        """GET /myself — quick auth check."""
        resp = self._client.get("/myself")
        _raise_for_jira(resp)
        return resp.json()

    def create_issue(self, project_key: str, draft: TicketDraft) -> dict:
        """Create a single issue. Returns {"key": "PROJ-123", ...}."""
        body: dict = {
            "fields": {
                "project": {"key": project_key},
                "summary": draft.summary,
                "description": self._to_adf(draft.description),
                "issuetype": {"name": draft.issue_type},
                "priority": {"name": draft.priority},
            }
        }
        if draft.labels:
            body["fields"]["labels"] = draft.labels

        def _do():
            resp = self._client.post("/issue", json=body)
            _raise_for_jira(resp)
            return resp.json()

        return _retry_request(_do)

    def create_issues_parallel(
        self, project_key: str, drafts: list[TicketDraft]
    ) -> list[dict]:
        """Create multiple issues concurrently."""
        with ThreadPoolExecutor(max_workers=5) as pool:
            futures = [
                pool.submit(self.create_issue, project_key, draft)
                for draft in drafts
            ]
            return [f.result() for f in futures]

    def get_transitions(self, issue_key: str) -> list[dict]:
        """Get available transitions for an issue."""
        resp = self._client.get(f"/issue/{issue_key}/transitions")
        _raise_for_jira(resp)
        return resp.json()["transitions"]

    def transition_issue(self, issue_key: str, transition_id: str) -> None:
        """Transition an issue to a new status."""
        resp = self._client.post(
            f"/issue/{issue_key}/transitions",
            json={"transition": {"id": transition_id}},
        )
        _raise_for_jira(resp)

    def transition_if_needed(self, issue_key: str, target_status: str) -> bool:
        """Transition to target_status if possible. Returns True if transitioned."""
        transitions = self.get_transitions(issue_key)
        for t in transitions:
            if t["to"]["name"].lower() == target_status.lower():
                self.transition_issue(issue_key, t["id"])
                return True
        return False

    def search_jql(self, jql: str, max_results: int = 50) -> list[dict]:
        """Search issues using JQL."""
        resp = self._client.get(
            "/search",
            params={"jql": jql, "maxResults": max_results},
        )
        _raise_for_jira(resp)
        return resp.json()["issues"]

    @staticmethod
    def _to_adf(text: str) -> dict:
        """Convert plain text to Atlassian Document Format (ADF)."""
        return {
            "version": 1,
            "type": "doc",
            "content": [
                {
                    "type": "paragraph",
                    "content": [{"type": "text", "text": text}],
                }
            ],
        }

    @staticmethod
    def from_adf(adf: dict) -> str:
        """Extract plain text from Atlassian Document Format (ADF)."""
        texts = []
        for block in adf.get("content", []):
            for inline in block.get("content", []):
                if inline.get("type") == "text":
                    texts.append(inline.get("text", ""))
        return " ".join(texts)

    def add_comment(self, issue_key: str, body: str) -> dict:
        """Add a comment to an issue."""
        resp = self._client.post(
            f"/issue/{issue_key}/comment",
            json={"body": self._to_adf(body)},
        )
        _raise_for_jira(resp)
        return resp.json()

    def close(self) -> None:
        self._client.close()
