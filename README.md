<!-- mcp-name: io.github.nathandatatest/taskpred -->
# Taskpred MCP & CLI (`taskpred-mcp`)

Zero-dependency stdio MCP server and terminal CLI for navigating a [Taskpred](https://taskpred.com) workspace with scoped Bearer tokens (`tp_live_*`).

## Installation

```sh
pip install taskpred-mcp
# or run directly with uvx:
uvx taskpred-mcp
```

## Quickstart (Stdio MCP)

Mint a 7-day project-pinned token from your workspace browser session (**Workspace preferences → API tokens** or, for site administrators, **Settings → Accounts → API tokens**). Replace `https://your-workspace.example` with the workspace URL from your invitation and `tp_live_...` with your token before configuring your MCP client.

```json
{
  "mcpServers": {
    "taskpred": {
      "command": "taskpred-mcp",
      "env": {
        "TASKPRED_URL": "https://your-workspace.example",
        "TASKPRED_TOKEN": "tp_live_..."
      }
    }
  }
}
```

## CLI Usage

```sh
export TASKPRED_URL="https://your-workspace.example"
export TASKPRED_TOKEN="tp_live_..."
taskpred-cli check
taskpred-cli projects list
taskpred-cli digest 1
taskpred-cli issues list --project-id 1
taskpred-cli forecasts list 1
taskpred-cli forecasts quote 1 1 --side yes --shares 10
```

Use the project and forecast IDs shown in your results in place of the example IDs. Check the quoted cost and probability. If you want to buy the quoted shares using virtual credits, enter the quote's `version` and use a new key for this purchase.

```sh
printf 'Quote version: '
read -r quote_version
taskpred-cli forecasts confirm 1 1 --side yes --shares 10 --version "$quote_version" --idempotency-key YOUR_UNIQUE_TRADE_KEY
```

Replace `YOUR_UNIQUE_TRADE_KEY` before your first attempt. Reuse the same key if you retry that purchase after an interrupted response. If Taskpred reports that the price changed, request a new quote and review it before confirming.

See the [Agent API guide](https://taskpred.com/agents) for full documentation.
