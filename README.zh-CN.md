# 小开物 (UnfoldX) — AI 讲解视频 CLI、MCP Server 与 Agent Skills

[English](README.md) | **简体中文**

把 PDF、文档、网页链接或一个主题交给小开物主 Agent，拿回一条做好的讲解视频。可以用命令行、MCP 或 Agent Skill 调用。

[官网](https://www.xiaokaiwu.com/?utm_source=mcp&utm_medium=referral&utm_campaign=github-readme) · [视频案例](https://www.xiaokaiwu.com/showcase?utm_source=mcp&utm_medium=referral&utm_campaign=github-readme) · [MCP 与 CLI 接入指南](https://www.xiaokaiwu.com/blog/mcp-cli-guide/?utm_source=mcp&utm_medium=referral&utm_campaign=github-readme)

## 一行命令接入（0.11.5+）

先装好 [uv](https://docs.astral.sh/uv/)，在终端运行（PowerShell 也可以）：

```sh
uvx unfoldx@latest setup
```

在浏览器里核对并批准设备码，然后新开一个宿主会话，就可以说：「用小开物把这份 PDF 做成讲解视频」。
浏览器没打开时，用终端显示的链接和设备码。只想预览会改哪些文件，运行 `uvx unfoldx@latest setup --dry-run`。

支持 Claude Code、Codex、Cursor、Gemini CLI、WorkBuddy、OpenClaw、Qwen、Kimi Code 和 DeepSeek Harness。

## 能做什么

- **文档 / PDF / 链接转讲解视频**：提交主题、本地文件或链接，跟进进度，回答路线和分镜确认，下载 MP4、封面或 ZIP。
- **管理素材、配音、封面和品牌**：试听发音，生成和挑选封面，查看当天可用积分。
- **花费由你批准**：超出 Key 预算的花费，要你在网页上确认。
- **多平台填表发布**：交给「小开物 极速成片」浏览器插件，在抖音、小红书、B站、视频号填好发布页，最后由你点发布。

## 只装 MCP Server

```bash
uvx unfoldx@latest setup               # 已安装并登录过命令行可跳过
uv tool install unfoldx-mcp
# Claude Code；Codex 用 codex mcp add
claude mcp add unfoldx -- unfoldx-mcp
```

其他宿主的配置见 [`mcp/README.md`](mcp/README.md)。

## 只装 Agent Skill

```bash
npx skills add unfoldx-ai/unfoldx   # Claude Code / Cursor / Codex / Antigravity
clawhub install unfoldx             # OpenClaw
skillhub install unfoldx            # WorkBuddy / 腾讯 SkillHub
```

## 浏览器插件

「小开物 极速成片」把正在看的网页、选中的文字或截图做成讲解视频。安装入口：[xiaokaiwu.com/connections](https://www.xiaokaiwu.com/connections?tab=extension&utm_source=mcp&utm_medium=referral&utm_campaign=github-readme)，也可以从 [Releases](https://github.com/unfoldx-ai/unfoldx/releases) 下载 zip 后以开发者模式加载。

## 更多

- 命令和退出码：[`docs/cli-reference.md`](docs/cli-reference.md)
- 更新记录：[`CHANGELOG.md`](CHANGELOG.md)
