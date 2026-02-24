"""Config loading and saving for ~/.jirabot/config.yaml."""

from __future__ import annotations

import os
from pathlib import Path

import yaml

from jirabot.models import AppConfig

CONFIG_DIR = Path.home() / ".jirabot"
CONFIG_FILE = CONFIG_DIR / "config.yaml"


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


def get_jira_token() -> str:
    """Read JIRA_API_TOKEN from environment."""
    token = os.environ.get("JIRA_API_TOKEN")
    if not token:
        raise SystemExit("Set JIRA_API_TOKEN env var (https://id.atlassian.com/manage-profile/security/api-tokens)")
    return token


def get_anthropic_key() -> str:
    """Read ANTHROPIC_API_KEY from environment."""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise SystemExit("Set ANTHROPIC_API_KEY env var")
    return key
