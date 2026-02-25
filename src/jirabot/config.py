"""Config and credential management for ~/.jirabot/."""

from __future__ import annotations

import json
import os
from pathlib import Path

import yaml

from jirabot.models import AppConfig

CONFIG_DIR = Path.home() / ".jirabot"
CONFIG_FILE = CONFIG_DIR / "config.yaml"
CREDENTIALS_FILE = CONFIG_DIR / "credentials.json"


# --- Config ---


def load_config() -> AppConfig:
    """Load and validate config from ~/.jirabot/config.yaml."""
    if not CONFIG_FILE.exists():
        raise SystemExit("No config found. Run: jirabot init")
    raw = yaml.safe_load(CONFIG_FILE.read_text())
    return AppConfig(**raw)


def save_config(config: AppConfig) -> None:
    """Write config to ~/.jirabot/config.yaml."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    data = config.model_dump(exclude_none=True)
    CONFIG_FILE.write_text(yaml.dump(data, default_flow_style=False, sort_keys=False))


# --- Credentials ---


def save_credentials(anthropic_key: str, jira_token: str) -> None:
    """Write credentials to ~/.jirabot/credentials.json with restricted permissions."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    data = {
        "anthropic_api_key": anthropic_key,
        "jira_api_token": jira_token,
    }
    CREDENTIALS_FILE.write_text(json.dumps(data, indent=2))
    CREDENTIALS_FILE.chmod(0o600)


def load_credentials() -> dict:
    """Load credentials from JSON file. Returns empty dict if not found."""
    if not CREDENTIALS_FILE.exists():
        return {}
    try:
        return json.loads(CREDENTIALS_FILE.read_text())
    except (json.JSONDecodeError, OSError):
        return {}


def get_jira_token() -> str:
    """Read Jira API token from credentials.json, fallback to env var."""
    creds = load_credentials()
    token = creds.get("jira_api_token") or os.environ.get("JIRA_API_TOKEN")
    if not token:
        raise SystemExit(
            "No Jira token found. Run: jirabot init\n"
            "Or set JIRA_API_TOKEN env var"
        )
    return token


def get_anthropic_key() -> str:
    """Read Anthropic API key from credentials.json, fallback to env var."""
    creds = load_credentials()
    key = creds.get("anthropic_api_key") or os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise SystemExit(
            "No Anthropic API key found. Run: jirabot init\n"
            "Or set ANTHROPIC_API_KEY env var"
        )
    return key
