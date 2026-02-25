# jirabot

CLI tool that automates Jira workflow management using Claude AI. Turn natural language brain dumps into structured Jira tickets, sync GitHub PRs to Jira, generate standups, and reconcile untracked work.

## Features

- **Brain Dump → Tickets** — describe your work in plain English, Claude creates properly structured Jira tickets
- **GitHub PR ↔ Jira** — link PRs to tickets, sync statuses, post AI-generated summaries
- **Daily Standup** — auto-generate standup reports from git activity
- **Weekly Reconciliation** — find work done in git with no Jira ticket and bulk-create them
- **Git Hooks** — auto-transition tickets when you commit or switch branches

## Prerequisites

- Python 3.11+
- [uv](https://docs.astral.sh/uv/) (recommended) or pip
- [gh](https://cli.github.com/) CLI (for GitHub integration)
- Jira Cloud account with [API token](https://id.atlassian.com/manage-profile/security/api-tokens)
- [Anthropic API key](https://console.anthropic.com/settings/keys)

## Install

```bash
# From GitHub
uv tool install git+https://github.com/rpsadarangani/jirabot.git

# Or from source
git clone https://github.com/rpsadarangani/jirabot.git
cd jirabot
uv tool install -e .
```

Restart your shell or run `source ~/.zshenv` to pick up the PATH.

## Setup

```bash
jirabot init
```

This will:
1. Prompt for your Jira Cloud URL, email, and project key
2. Prompt for your Jira API token and Anthropic API key (masked input)
3. Test connectivity to both Jira and Claude
4. Save config to `~/.jirabot/config.yaml` and credentials to `~/.jirabot/credentials.json`

Credentials are stored with `0600` permissions. Environment variables (`JIRA_API_TOKEN`, `ANTHROPIC_API_KEY`) also work as fallback.

## Usage

### Brain Dump → Tickets

```bash
# Create tickets from natural language
jirabot dump "fixed the auth bug, started working on rate limiter, need to migrate the database"

# Dry run (parse only, no Jira calls)
jirabot dump --dry-run "fixed login bug, need to add caching"

# Read from file
jirabot dump --file notes.txt

# Skip confirmation
jirabot dump -y "urgent: fix payment processing"
```

Claude infers issue type (Bug/Story/Task), priority, status, and labels from your text.

### GitHub PR Integration

```bash
# Create a PR with Jira ticket context auto-populated
# (extracts ticket key from branch name, e.g. feature/PROJ-123-auth)
jirabot pr create

# Link current PR to a new Jira ticket (AI-generated from PR content)
jirabot pr link

# Sync all PR statuses to Jira (merged → Done, open → In Progress)
jirabot pr sync

# Post AI-generated PR summary to linked Jira ticket
jirabot pr summary
```

### Daily Standup

```bash
# Generate standup from last 24h of git activity
jirabot standup

# Post ticket update comments to Jira
jirabot standup --post

# Custom time range
jirabot standup --since "2 days ago"
```

### Weekly Reconciliation

```bash
# Find untracked git work from the past week
jirabot reconcile

# Look back 14 days
jirabot reconcile --days 14

# Dry run
jirabot reconcile --dry-run
```

### Git Hooks

```bash
# Install post-commit and post-checkout hooks
jirabot hooks install

# Remove hooks
jirabot hooks uninstall
```

Hooks auto-transition Jira tickets to "In Progress" when you commit or checkout a branch with a ticket reference (e.g. `PROJ-123`).

### Config

```bash
# Show current config
jirabot config show
```

## Configuration

Config file: `~/.jirabot/config.yaml`

```yaml
jira:
  url: https://yourteam.atlassian.net
  email: you@company.com
  project_key: PROJ
defaults:
  issue_type: Task
  priority: Medium
claude:
  model: claude-sonnet-4-20250514
```

Credentials file: `~/.jirabot/credentials.json` (not committed, `0600` permissions)

## Setup on a New Machine

```bash
uv tool install git+https://github.com/rpsadarangani/jirabot.git
jirabot init
```

That's it — 2 commands, ~30 seconds.

## License

MIT
