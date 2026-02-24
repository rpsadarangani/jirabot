"""Thin httpx wrapper for Jira Cloud REST API v3."""

from __future__ import annotations

from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING

import httpx

if TYPE_CHECKING:
    from jirabot.models import TicketDraft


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
        resp.raise_for_status()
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
        resp = self._client.post("/issue", json=body)
        resp.raise_for_status()
        return resp.json()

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
        resp.raise_for_status()
        return resp.json()["transitions"]

    def transition_issue(self, issue_key: str, transition_id: str) -> None:
        """Transition an issue to a new status."""
        self._client.post(
            f"/issue/{issue_key}/transitions",
            json={"transition": {"id": transition_id}},
        ).raise_for_status()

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
        resp.raise_for_status()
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

    def close(self) -> None:
        self._client.close()
