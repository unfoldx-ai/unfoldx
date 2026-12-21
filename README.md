# 小开物 (UnfoldX) — AI Explainer Video CLI, MCP Server & Agent Skills

> **Turn PDFs, docs, topics, or URLs into finished explainer videos** via CLI, MCP, or Agent Skills.  
> **小开物 (UnfoldX)** 官方开源工具集：一键将文档、PDF、网页链接或主题交给小开物主 Agent，自动生成高质量 AI 讲解视频与科普短片。

Thin clients and the open API contract for **[小开物 (UnfoldX)](https://www.xiaokaiwu.com/?utm_source=mcp&utm_medium=referral&utm_campaign=github-readme)**: a zero-dependency CLI (`unfoldx`), a stdio MCP server (`unfoldx-mcp`), and portable Agent Skills (`SKILL.md`). No engine internals.

## What You Can Do / 核心能力

- **Doc / PDF / URL to Explainer Video（文档/PDF/链接转讲解视频）**：Submit a topic, local file, or link, follow progress with resumable cursors, answer route/storyboard cards, and download the finished MP4, cover, or ZIP bundle.
- **Works Across AI Coding Agents（全生态 Agent 兼容）**：Native support for **Claude Code, Codex, Cursor, Gemini CLI, WorkBuddy (SkillHub), OpenClaw, Qwen, Kimi Code, and DeepSeek Harness**.
- **Full Resource Control（素材/配音/封面/品牌管理）**：Manage materials, audition speech pronunciations, generate/select covers, inspect daily credits, and enforce user-approved spending limits.
- **Browser Extension Handover（多平台分发插件）**：Hand finished videos to the `小开物 极速成片` browser extension to pre-fill uploads for 抖音 / 小红书 / B站 / 视频号 (user clicks Publish).

## Repository Layout

```text
├── cli/                      # `unfoldx` CLI — stdlib-only HTTPS client (PyPI: unfoldx)
├── mcp/                      # `unfoldx-mcp` — stdio MCP server over the same client (PyPI: unfoldx-mcp)
├── skills/
│   ├── unfoldx/              # Unified all-in-one skill (CLI/MCP/extension setup + video + resource workflow)
│   ├── doc-to-video/         # Core video creation & workspace/resource skill
│   └── publish-with-extension/ # Browser extension multi-platform handover skill
└── docs/                     # Full CLI & exit-code reference
```

## Quick Start

### 一行命令 MCP / CLI 接 9 大 AI · One-line setup (0.11.5+)

With [uv](https://docs.astral.sh/uv/) on PATH, run this in a terminal (including PowerShell):

```sh
uvx unfoldx@latest setup
```

在浏览器中核对并批准设备码，然后新开宿主会话，就可以让它「用小开物把这份 PDF 做成讲解视频」。
如果浏览器没打开，请使用终端显示的链接和设备码。预览用 `uvx unfoldx@latest setup --dry-run`。

- **CLI + Skill** — uvx runs the latest installer even if you have an older CLI. Setup reuses a current CLI or one supplied by `unfoldx-mcp`, upgrades older uv tools with their original extras, and installs a persistent CLI on fresh machines. No Node.js or shell script required. If the uv tool bin directory is outside PATH, use `uvx unfoldx whoami` to verify access.
- **Detection** — setup checks for commands on PATH or user data directories. Codex, Gemini CLI, Qwen, Kimi Code and DeepSeek Harness can read the shared `~/.agents/skills/unfoldx/SKILL.md`, installed even with no hosts detected. Detected Claude Code, Cursor, WorkBuddy and OpenClaw also get a copy under `~/.claude`, `~/.cursor`, `~/.workbuddy` and `~/.openclaw` respectively, in `skills/unfoldx/SKILL.md`. DeepSeek Harness also honors `DSH_AGENTS_HOME`. If a GUI app has no directory yet, launch it once and rerun setup.
- **Safe reruns** — setup skips unchanged skills, saves modified or unrecognized files beside them as `SKILL.md.<unique>.bak` before atomic replacement, and leaves other files and MCP settings alone. It prints a restore command for each backup. Device approval is skipped without a TTY or in CI (set `UNFOLDX_TOKEN`). Use `--no-login` to skip authentication entirely. If interrupted, rerun to finish. Dry-run previews paths without installing tools, writing skills or contacting the API (uvx itself may download/cache the installer). If every skill destination is skipped, setup exits 6 (`no_skill_target`). If the installed `unfoldx` is not on PATH, run `uv tool update-shell`; if an older copy earlier on PATH shadows it, setup prints both paths so you can reorder PATH. When an older CLI is kept, the last line shows the upgrade command; if its version cannot be read, setup says so instead of suggesting an upgrade. Setup requests a new device code only when no credential is stored or the stored one is rejected. Missing scopes, rate limits and timeouts exit with their own code (3, 4, 8) and keep `retry_after_sec` and `details`.
- **Optional MCP** — the one-liner connects agents through the CLI skill. For native MCP tools, follow the separate registration instructions below.

### Manual alternatives

#### Install only the CLI (PyPI: `unfoldx`)

```bash
pip install -U unfoldx   # or: uv tool install unfoldx
unfoldx doctor           # check credentials, connectivity, version
unfoldx login            # device code flow, approved in your browser
unfoldx runs submit --goal "讲清楚量子纠缠" --file notes.pdf --json
unfoldx runs wait <run_id> --json
unfoldx runs answer <run_id> --route template --json
unfoldx runs wait <run_id> --json
unfoldx artifacts download <run_id>.video --out ./out --json
```

#### Install the MCP Server (PyPI: `unfoldx-mcp`)

```bash
uv tool install unfoldx-mcp            # after setup, reuse the installed CLI and its login
claude mcp add unfoldx -- unfoldx-mcp  # Claude Code (or codex / gemini / qwen mcp add)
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

#### Glama MCP Server Listing

[![unfoldx-mcp MCP server](https://glama.ai/mcp/servers/unfoldx-ai/unfoldx/badge)](https://glama.ai/mcp/servers/unfoldx-ai/unfoldx)

View [`unfoldx-mcp` on Glama](https://glama.ai/mcp/servers/unfoldx-ai/unfoldx) to:
- browse the server's tools and check its quality score
- test the server online using [MCP Inspector](https://glama.ai/mcp/inspector)

#### Install only the Agent Skill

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

The public contract lives in `cli/src/unfoldx_cli/openapi.json` and is shipped with the stdlib-only CLI package and shared by MCP.

## Browser Extension (`小开物 极速成片`)

小开物 极速成片 turns the page you are reading, selected text, or a screenshot into an explainer video in the browser side panel, and pre-fills publishing forms for 抖音 / 小红书 / B站 / 视频号. Until Chrome Web Store review completes, download the zip from the [latest extension release](https://github.com/unfoldx-ai/unfoldx/releases) and load it unpacked (`chrome://extensions` → Developer mode → Load unpacked), or visit [xiaokaiwu.com/connections?tab=extension](https://www.xiaokaiwu.com/connections?tab=extension&utm_source=mcp&utm_medium=referral&utm_campaign=github-readme).

## Design Principles

- **One contract.** The CLI and the MCP server are adapters over the same HTTP API and answer with the same `unfoldx.v2` envelope.
- **Agent-first, user-approved.** Agents follow runs with resumable cursors and closed-set errors; `unfoldx credits` says what a key may still spend today, and spending above that budget is confirmed by the user on the web.
- **Fail loud, leak nothing.** Errors are actionable but never expose server internals; tokens are redacted from every output path and bound to the API that issued them.
