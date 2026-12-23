<!-- mcp-name: io.github.nathandatatest/taskpred -->
# Taskpred MCP & CLI (`taskpred-mcp`)

Zero-dependency MIT stdio MCP server and terminal CLI for navigating a [Taskpred](https://taskpred.com) workspace with scoped Bearer tokens (`tp_live_*`).

Distributed directly via open-source GitHub infrastructure — **GitHub Releases**, a **GitHub Pages PEP 503 Simple Package Index**, **GitHub Container Registry (GHCR)**, and the hosted **Streamable HTTP MCP endpoint** (`https://app.taskpred.com/mcp`).

## Installation (No PyPI Required)

### 1. PEP 503 Simple Package Index (GitHub Pages)
```sh
pip install --extra-index-url https://nathandatatest.github.io/taskpred-mcp/simple/ taskpred-mcp
# or run directly with uvx:
uvx --index https://nathandatatest.github.io/taskpred-mcp/simple/ taskpred-mcp
```

### 2. Direct GitHub Release Wheel
```sh
pip install https://github.com/nathandatatest/taskpred-mcp/releases/download/v0.2.0/taskpred_mcp-0.2.0-py3-none-any.whl
```

### 3. Direct Git URL
```sh
pip install "git+https://github.com/nathandatatest/taskpred-mcp.git@v0.2.0"
```

### 4. Docker / GHCR OCI Image
```sh
docker run -i --rm \
  -e TASKPRED_URL="https://app.taskpred.com" \
  -e TASKPRED_TOKEN="tp_live_..." \
  ghcr.io/nathandatatest/taskpred-mcp:0.2.0
```

## Quickstart (Stdio MCP)

Mint a 7-day project-pinned token from your workspace browser session (**Workspace preferences → API tokens** or **Settings → Accounts → API tokens**).

```json
{
  "mcpServers": {
    "taskpred": {
      "command": "taskpred-mcp",
      "env": {
        "TASKPRED_URL": "https://app.taskpred.com",
        "TASKPRED_TOKEN": "tp_live_..."
      }
    }
  }
}
```

## Remote Streamable HTTP MCP

Connect directly without local installation via `POST https://app.taskpred.com/mcp` with header:
```
Authorization: Bearer tp_live_...
```

## CLI Usage

```sh
export TASKPRED_URL="https://app.taskpred.com"
export TASKPRED_TOKEN="tp_live_..."
taskpred-cli check
taskpred-cli projects list
taskpred-cli digest 1
taskpred-cli issues list --project-id 1
taskpred-cli forecasts list 1
taskpred-cli forecasts quote 1 1 --side yes --shares 10
```

See the [Agent API guide](https://taskpred.com/agents) and [free PR audit](https://taskpred.com/audit) for full documentation.
