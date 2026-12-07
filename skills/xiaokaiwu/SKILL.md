---
slug: xiaokaiwu
name: xiaokaiwu
displayName: 小开物 (UnfoldX) AI 讲解视频与分发助手
version: 0.11.2
description: 调用小开物 (UnfoldX) 主 Agent 将主题、文档、PDF 或网页链接制作成高质量讲解视频，跟踪进度、回答路线/分镜/预算卡片、下载成片与封面、管理素材/作品/配音试听/品牌偏好与积分余额，并引导通过浏览器插件一键预填分发至抖音/小红书/B站/视频号；支持按需检测并安装 unfoldx CLI、unfoldx-mcp 与浏览器插件。当用户提到「小开物」「UnfoldX」「文档转视频」「把这篇做成讲解视频」「查看视频进度/积分」「导出成片」或「发布小开物视频到抖音/小红书/B站/视频号」时触发。
---

# 小开物 (UnfoldX) AI 讲解视频与分发助手

小开物 ([xiaokaiwu.com](https://www.xiaokaiwu.com/)) 主 Agent 可将主题、本地文件或网页链接制作成讲解视频。每次对话对应一个 **workspace**，每条指令对应一次 **run**。本 Skill 统一封装 **按需安装（CLI / MCP / 浏览器插件）→ 视频生成与资源管理 → 外站插件分发交接** 全流程，不在本地渲染视频。

---

## 一、环境自检与按需安装（未装时引导或自动安装）

执行任务前先检查本机环境，按需安装所需组件（已安装则直接跳过）：

### 1. `unfoldx` CLI（必选，纯标准库客户端）
先运行 `unfoldx doctor --json`。若命令不存在，征得用户同意后按需安装：
```bash
# 方式 A：uv（推荐，独立环境）
uv tool install unfoldx

# 方式 B：pip
pip install -U unfoldx
```
- **登录鉴权**：检查 `unfoldx whoami --json`。未登录时可直接在后台运行 `unfoldx login`（设备码授权，最多阻塞 10 分钟），命令输出授权链接和验证码后**立即发给用户**并在浏览器等待其确认。
- **安全红线**：绝不代用户点击授权，绝不要求用户粘贴 API Key 或密码，也绝不从其他 MCP 宿主配置中读取密钥；CLI 与 `unfoldx-mcp` 共享同一套本地登录态。
- 若 `unfoldx doctor --json` 返回 `ok_all: false`，将失败检查项原样展示给用户并停止。

### 2. `unfoldx-mcp` MCP Server（可选，仅当用户希望注册到 MCP 宿主时安装）
若用户要在 Claude Code / Codex / Cursor / WorkBuddy / Gemini CLI / Qwen / Kimi / DeepSeek Harness 中通过 MCP 工具调用小开物：
```bash
# 一并安装 MCP Server、CLI 与系统钥匙串支持
uv tool install unfoldx-mcp --with-executables-from unfoldx --with keyring
# 或：pip install unfoldx-mcp 'unfoldx[keychain]'

# 注册示例（按用户所用宿主选其一，无需在配置中写任何密钥）
claude mcp add unfoldx -- unfoldx-mcp
codex mcp add unfoldx -- unfoldx-mcp
gemini mcp add -s user unfoldx unfoldx-mcp
qwen mcp add -s user unfoldx unfoldx-mcp
```
- 注册后需新开对话加载 MCP 工具，可用 `unfoldx_credits` 验证连通与今日剩余额度。默认提供 12 个核心工具，可按需通过 `--toolsets core,works,covers,speech,settings,brands,shares`（或 `--toolsets all`）扩展。

### 3. 「小开物 极速成片」浏览器插件（可选，仅网页一键成片或外站分发时需要）
- **优先入口**：引导用户打开小开物网页端「连接 → 浏览器插件」页面（`https://www.xiaokaiwu.com/connections?tab=extension`）。
- **离线/开发版安装**（Chrome Web Store 审核期间）：前往 [GitHub Releases](https://github.com/unfoldx-ai/unfoldx/releases) 下载最新版插件 `.zip` → 解压 → 打开 `chrome://extensions` → 开启「开发者模式」→「加载已解压的扩展程序」选择解压目录。

---

## 二、视频生成与跟进工作流（CLI）

1. **发起或定位任务**：
   - 新建视频：`unfoldx runs submit --goal "<用户需求>" [--file <本地文件>]... [--url <链接>]... --json`（务必保存 `command_id`、`run.run_id`、`run.workspace_id`）。
   - 同视频追改（如“开头改短一点”）：追加 `--workspace <workspace_id>`。
   - 查找已有项目：`unfoldx workspaces list --query "<标题>" --json`（翻页保持筛选条件并用 `next_cursor`），再 `unfoldx workspaces show <workspace_id> --json`。
   - 若提交响应丢失，原样重放同一命令即可幂等取回（`idempotent_replay: true`）；仅在用户明确要新做一条视频时加 `--new`。
2. **等待与交互卡片处理**：运行 `unfoldx runs wait <run_id> --json`（进度输出到 stderr）：
   - `exit 0`：本轮结束，检查 `result.message` 与 `result.ready`（仅 `ready: true` 表示新成片已交付）。
   - `exit 5` + `error.code = question_open`：主 Agent 发来交互卡片（路线与积分报价、分镜确认等）。先查 `unfoldx credits --json` 核对 `auto_approve_limit`，把问题和报价展示给用户（先读 `answer_schema` / `answer_examples`；若 `answerable: false` 则直接给审批链接）。用户确认后执行 `unfoldx runs answer <run_id> --route <route> --json`；若返回 `approval_required`（超预算），将 `error.details.approval_url` 交给用户在网页确认，绝不代选路线或绕过预算。随后继续 `runs wait`。
   - `exit 5` + `error.code = no_open_question`：存在仅网页可见的等待项，将 `error.details.web_url` 给用户，待其处理后再继续，不要空轮询。
   - `exit 8`（超时仍在跑）：带 `--after-seq <error.details.next_seq>` 继续 `runs wait`，绝不重提新单。
   - `exit 7`（失败/已取消）：如实告知用户，不盲目重试。
3. **取消任务**：`unfoldx runs cancel <run_id> --json`。
4. **下载与导出交付**：
   - 单项下载：`unfoldx artifacts download <run_id>.video --out ./unfoldx_out --json`（封面为 `<run_id>.cover`；每单独立子目录，覆盖旧文件须显式 `--overwrite`，汇报路径与 sha256；下载链接 1 小时有效，过期重新获取）。
   - 打包导出（推荐）：`unfoldx works export <run_id> --format zip --out ./unfoldx_out --json`。若缺少精确字幕文件，如实说明并提供逐字稿，绝不臆造 SRT 时间轴；提取音频为混音成品轨，非纯旁白。
5. **积分消耗查询**：`unfoldx runs usage <run_id> --json`（`usage_complete: false` 时不要把部分扣费当最终总价）。

### 资源扩展与错误码速查
- 操作素材/作品/风格/音色/封面/配音试听/品牌与偏好前，先调用 `unfoldx capabilities --json` 与对应 `--help`，通过 `materials list` / `works list` / `catalogs` 查真实 ID，禁止猜测 ID 或重复上传。
- 常见退出码：`3` 未登录/过期/缺权限（引导 `unfoldx login`）｜`4` 限流（`retryable` 时等 `retry_after_sec` 重试一次）｜`5` 未找到或有待答卡片｜`8` 超时续等｜`9` 合规拦截（如实告知，禁止改写绕过）。
- 完整 CLI 参考：<https://github.com/unfoldx-ai/unfoldx/blob/main/docs/cli-reference.md>

---

## 三、分发到抖音 / 小红书 / B站 / 视频号（浏览器插件交接）

小开物 CLI 与 MCP **不支持**代替用户向外部视频平台发布（`unfoldx publishing` 不存在，也不存在 `/v2/publishing/*` 接口；API Key 的 `publish:confirm` 仅限站内「作品广场」）。外站发布必须由用户通过浏览器插件亲自确认：

1. 先确认成片已生成并下载到本地，告知用户文件路径（`unfoldx works download <run_id> --out ./out --json`）。
2. 检查用户是否已装「小开物 极速成片」浏览器插件；未安装则按第一节指引安装。
3. 指导用户操作：在网页端打开该成片的「发布卡片」（或打开插件侧边栏）→ 选择目标平台（抖音 / 小红书 / B站 / 视频号）→ 让插件自动填充标题、简介与封面 → **由用户本人点击「发布」**（可顺手帮用户拟好各平台标题与文案供粘贴）。
4. 发布完成后，如产品需要回填数据，请用户提供作品链接；未拿到链接前不要宣称已上线。
5. **严禁**驱动浏览器代点「发布」，严禁索要平台账号密码或 Cookie。
