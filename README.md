# UnfoldX — AI Explainer Video CLI, MCP Server & Agent Skills

**English** | [简体中文](README.zh-CN.md)

> **Turn PDFs, docs, topics, or URLs into finished explainer videos** from Claude Code, Codex, Cursor, or your terminal.

[Website](https://unfoldx.ai/?utm_source=mcp&utm_medium=referral&utm_campaign=github-readme) · [Pricing](https://unfoldx.ai/pricing?utm_source=mcp&utm_medium=referral&utm_campaign=github-readme) · [MCP & CLI guide](https://unfoldx.ai/blog/en/mcp-cli-guide/?utm_source=mcp&utm_medium=referral&utm_campaign=github-readme)

## Quick Start

With [uv](https://docs.astral.sh/uv/) installed, run this in a terminal (including PowerShell):

```sh
uvx unfoldx@latest setup
```

Check and approve the device code in your browser, start a new session in your agent, then ask:

> Use UnfoldX to turn this PDF into an explainer video.

If the browser does not open, use the link and code printed in the terminal. Preview the changes first with `uvx unfoldx@latest setup --dry-run`.

<details>
<summary>What setup installs, and how reruns behave</summary>

- **CLI + Skill** — uvx runs the latest installer even if you have an older CLI. Setup reuses a current CLI or one supplied by `unfoldx-mcp`, upgrades older uv tools with their original extras, and installs a persistent CLI on fresh machines. No Node.js or shell script required. If the uv tool bin directory is outside PATH, use `uvx unfoldx whoami` to verify access.
- **Detection** — setup checks for commands on PATH or user data directories. Codex, Gemini CLI, Qwen, Kimi Code and DeepSeek Harness can read the shared `~/.agents/skills/unfoldx/SKILL.md`, installed even with no hosts detected. Detected Claude Code, Cursor, WorkBuddy and OpenClaw also get a copy under `~/.claude`, `~/.cursor`, `~/.workbuddy` and `~/.openclaw` respectively, in `skills/unfoldx/SKILL.md`. DeepSeek Harness also honors `DSH_AGENTS_HOME`. If a GUI app has no directory yet, launch it once and rerun setup.
- **Safe reruns** — setup skips unchanged skills, saves modified or unrecognized files beside them as `SKILL.md.<unique>.bak` before atomic replacement, and leaves other files and MCP settings alone. It prints a restore command for each backup. Device approval is skipped without a TTY or in CI (set `UNFOLDX_TOKEN`). Use `--no-login` to skip authentication entirely. If interrupted, rerun to finish. Dry-run previews paths without installing tools, writing skills or contacting the API (uvx itself may download/cache the installer). If every skill destination is skipped, setup exits 6 (`no_skill_target`). If the installed `unfoldx` is not on PATH, run `uv tool update-shell`; if an older copy earlier on PATH shadows it, setup prints both paths so you can reorder PATH. When an older CLI is kept, the last line shows the upgrade command; if its version cannot be read, setup says so instead of suggesting an upgrade. Setup requests a new device code only when no credential is stored or the stored one is rejected. Missing scopes, rate limits and timeouts exit with their own code (3, 4, 8) and keep `retry_after_sec` and `details`.
- **Optional MCP** — the one-liner connects agents through the CLI skill. For native MCP tools, follow the separate registration instructions below.

</details>

## What You Can Do

- **Doc / PDF / URL to explainer video**: submit a topic, local file, or link, follow progress with resumable cursors, answer route and storyboard cards, and download the finished MP4, cover, or ZIP bundle.
- **Works across AI coding agents**: Claude Code, Codex, Cursor, Gemini CLI, WorkBuddy (SkillHub), OpenClaw, Qwen, Kimi Code, and DeepSeek Harness.
- **Full resource control**: manage materials, audition speech pronunciations, generate and select covers, and inspect daily credits.
- **You approve the spending**: a run that would exceed the key's budget waits for your confirmation on the web.

This repository holds thin clients and the open API contract: a lightweight CLI (`unfoldx`), a stdio MCP server (`unfoldx-mcp`), and portable Agent Skills (`SKILL.md`). No engine internals.

## Manual Installation

### Install only the CLI (PyPI: `unfoldx`)

```bash
pip install -U unfoldx   # or: uv tool install unfoldx
unfoldx doctor           # check credentials, connectivity, version
unfoldx login            # device code flow, approved in your browser
unfoldx runs submit --goal "Explain quantum entanglement" --file notes.pdf --json
unfoldx runs wait <run_id> --json
unfoldx runs answer <run_id> --route template --json
unfoldx runs wait <run_id> --json
unfoldx artifacts download <run_id>.video --out ./out --json
```

### Install the MCP Server (PyPI: `unfoldx-mcp`)

```bash
uv tool install unfoldx-mcp            # after setup, reuse the installed CLI and its login
# Claude Code (or codex / gemini / qwen mcp add)
claude mcp add unfoldx -- unfoldx-mcp
```

Or add the standard `mcpServers` JSON config (for Claude Desktop, Cursor, Kimi Code, ModelScope, Smithery, etc.):

```json
{
  "mcpServers": {
    "unfoldx": {
      "command": "uvx",
      "args": ["unfoldx-mcp"],
      "env": {
        "UNFOLDX_TOKEN": "<your-unfoldx-token>"
      }
    }
  }
}
```

See [`mcp/README.md`](mcp/README.md) for DeepSeek Harness and full toolset options (`--toolsets all`).

### Glama MCP Server Listing

[![unfoldx-mcp MCP server](https://glama.ai/mcp/servers/unfoldx-ai/unfoldx/badge)](https://glama.ai/mcp/servers/unfoldx-ai/unfoldx)

View [`unfoldx-mcp` on Glama](https://glama.ai/mcp/servers/unfoldx-ai/unfoldx) to:
- browse the server's tools and check its quality score
- test the server online using [MCP Inspector](https://glama.ai/mcp/inspector)

### Install only the Agent Skill

```bash
# Multi-host Agent Skills (Claude Code / Cursor / Codex / Antigravity)
npx skills add unfoldx-ai/unfoldx

# ClawHub (OpenClaw)
clawhub install unfoldx

# WorkBuddy / Tencent SkillHub (China)
skillhub install unfoldx
```

## Environment & API Base

The CLI and MCP server talk to production (`https://api.unfoldx.ai/api`) by default; set `UNFOLDX_API_BASE=https://dev.unfoldx.ai/api` for the development site. Logins are stored per API base, so after upgrading from 0.6.x (which defaulted to the development site) run `unfoldx login` again, and unset any `UNFOLDX_TOKEN` issued by the development site.

The public contract lives in `cli/src/unfoldx_cli/openapi.json` and is shipped with the CLI package and shared by MCP.

## Browser Extension

The UnfoldX browser extension turns the page you are reading, selected text, or a screenshot into an explainer video in the browser side panel. Download the zip from the [latest extension release](https://github.com/unfoldx-ai/unfoldx/releases) and load it unpacked (`chrome://extensions` → Developer mode → Load unpacked), or [open Connections on UnfoldX](https://unfoldx.ai/connections?tab=extension&utm_source=mcp&utm_medium=referral&utm_campaign=github-readme).

## Repository Layout

```text
├── cli/                      # `unfoldx` CLI — lightweight HTTPS client + Pillow cover preflight (PyPI: unfoldx)
├── mcp/                      # `unfoldx-mcp` — stdio MCP server over the same client (PyPI: unfoldx-mcp)
├── skills/
│   ├── unfoldx/              # Unified all-in-one skill (CLI/MCP/extension setup + video + resource workflow)
│   ├── doc-to-video/         # Core video creation & workspace/resource skill
│   └── publish-with-extension/ # Browser extension multi-platform handover skill
└── docs/                     # Full CLI & exit-code reference
```

## Design Principles

- **One contract.** The CLI and the MCP server are adapters over the same HTTP API and answer with the same `unfoldx.v2` envelope.
- **Agent-first, user-approved.** Agents follow runs with resumable cursors and closed-set errors; `unfoldx credits` says what a key may still spend today, and spending above that budget is confirmed by the user on the web.
- **Fail loud, leak nothing.** Errors are actionable but never expose server internals; tokens are redacted from every output path and bound to the API that issued them.
