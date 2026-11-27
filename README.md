# TECoSim Agent

<div align="center">
  <img src="./doc/img/logo.png" width="100%" />
</div>

> 从**跨层次建模**到**智能体设计**
> From **Cross-level Modeling** to **Agent Design**

## 简介 | Introduction
### 背景 | Background
现代显示系统是**多层次嵌套的复杂系统**（物理层 → 器件层 → 电路层 → 面板层 → 应用层 → 系统性能层）。层次间的深度耦合产生了横跨多层级的复杂现象——**电压降效应**（IR Drop）、**热电耦合效应**（Thermo-Electrical Coupling）、**显示残影**（Ghost Shadow）等，这些不良现象严重影响显示质量，且无法在单个层次分析捕捉。

Modern display systems are **multi-level nested complex systems** (Physical → Device → Circuit → Panel → Application → System Performance). The deep inter-level coupling produces complex phenomena spanning multiple layers — **IR drop**, **thermo-electrical coupling**, **ghost shadow** — which severely degrade display quality and cannot be captured by single-level analysis.

<div align="center">
  <img src="./doc/img/hierarchy_of_displays.png" width="100%" />
</div>

[TECoSim仿真器](https://github.com/YunTing-k/TECoSim)（暂未开源）正是为建模这些跨层次耦合效应而生，采用**自底向上逐层抽象**与**系统级端到端仿真**相结合的**跨层次协同仿真方法**。

The [TECoSim Simulator](https://github.com/YunTing-k/TECoSim) (not open-source yet) was built specifically to model these cross-level coupling effects, using a **cross-level co-simulation** approach combining **bottom-up abstraction** with **system-level end-to-end simulation**.

### 敏捷设计的困境 | Dilemma of Agile Design
TECoSim 面临两个核心瓶颈：
TECoSim faces two fundamental bottlenecks:

1. **门槛高** — 跨层级建模范式要求使用者同时掌握多个领域知识，难以快速上手
   **High barrier to entry** — mastering cross-level modeling requires knowledge across multiple domains
2. **依赖人工** — 仅有"设计→仿真"的单向流程，缺乏"指标→设计"的自动化优化
   **Manual tuning** — only "design→simulate" flow exists, lacking "spec→design" automation

以上问题催生了 **TECoSim Agent** 项目。
These limitations led to the **TECoSim Agent** project.

---

### 项目贡献 | Contribution of this Project

**意图-物理跨层对齐的设计范式 | Intent-Physics Cross-Level Alignment Paradigm**

传统设计流程中，设计意图需要专家 **手动拆解** 为可执行的设计-仿真迭代步骤，同时各仿真工具仅 **孤立考虑各个层级**、严重忽略层间耦合。最终导致系统性能 **缺乏全局可参考依据**，**设计效率低下**。
Traditional design requires experts to **manually translate** design intent into executable design-simulation iteration steps, while simulation tools **address each layer in isolation**, severely neglecting cross-level coupling. The result is a system-level evaluation with **no reliable global reference** and **inefficient design workflows**.

**TECoSim Agent** 深度嵌入跨层次建模的 TECoSim 仿真器到 LLM 智能体，结合专家工具和工作流编排，**实现设计意图到物理仿真的全层级贯通**。
**TECoSim Agent** deeply embeds the cross-level modeling TECoSim simulator into an LLM agent, combining expert tools and workflow orchestration — **achieving cross-level alignment from design intent to physical simulation**.

<div align="center">
  <img src="./doc/img/agent_tui.png" width="100%" />
</div>

**主要特性 | Key Features**

| # | 特性 Feature | 说明 Description |
|---|-------------|------------------|
| 1 | **通用智能体平台** General Agent Platform | 内置文件读写编辑、Bash执行、网页搜索获取、定时任务、多Agent并发协作、任务看板、MCP协议、技能框架等丰富工具，结合权限系统 / File I/O & edit, Bash execution, web search & fetch, cron tasks, parallel subagents, scoreboard, MCP, skill framework — with permission system |
| 2 | **跨层次工具无缝集成** Cross-Level Tool Integration | 自然语言描述目标，智能体自动完成从设计、仿真到验证的全流程，深度整合 TECoSim 跨层次协同仿真 / Describe goals in natural language — the agent handles the full design→simulate→verify workflow, deeply integrated with TECoSim cross-level co-simulation |
| 3 | **微信交互** WeChat Interaction | 通过微信 Bot 接收文字、语音（ASR 转写）、图片、视频、文件，支持双向多媒体回复 / Interact via WeChat Bot — text, voice (ASR), images, video, files — with bidirectional multimedia reply |

---

## 快速开始 | Quick Start

### 环境要求 | Requirements

- **Python**: 3.12.x（Windows 用户可使用预构建的 exe，无需安装 Python / Windows users can use the pre-built exe — no Python required）
- **操作系统 OS**: Windows / Linux / macOS
- **可选 Optional**: TECoSim 仿真器（如有需求请联系作者获取）/ TECoSim simulator (contact the author if needed)

### 安装与配置 | Installation and Configuration

#### 方式一：预构建 exe（Windows系统） | Option 1: Pre-Built exe (Windows OS)

1. 从 [Releases](https://github.com/YunTing-k/TECoSim-Agent/releases) 下载最新的 `TECoSim-Agent_win64.zip` / Download the latest `TECoSim-Agent_win64.zip` from [Releases](https://github.com/YunTing-k/TECoSim-Agent/releases)
2. 解压压缩包 / Unzip the archive
3. 直接跳到下方**配置**步骤 / Skip to the **Configuration** steps below

#### 方式二：源码安装（Linux/macOS/高级用户） | Option 2: Source Install (Linux/macOS/Advanced Users)

以下以 `venv` 为例创建虚拟环境（也可使用 `conda` 等工具）：
The following uses `venv` as an example (`conda` or other virtual environment tools also work):

```bash
# 1. 克隆仓库 | Clone the repository
git clone https://github.com/YunTing-k/TECoSimAgent.git
cd TECoSimAgent

# 2. 创建虚拟环境（推荐）| Create a virtual environment (recommended)
python -m venv venv
source venv/bin/activate      # Linux / macOS
venv\Scripts\activate         # Windows

# 3. 安装依赖 | Install dependencies
pip install -r requirements.txt
```

安装后，还需要配置 `./config/` 下的文件：
After installation, files in `./config/` need to be configured:

#### 1. API 连接配置 | API Connection (`api_configs.json`)

必须设置 LLM API 端点与密钥：
You must set your LLM API endpoint and key:

| 参数 Parameter | 说明 Description |
|-----------|-------------|
| `API_URL` | API 基地址 / API base URL (e.g., `https://api.deepseek.com`) |
| `API_KEY` | API 认证密钥 / API authentication key |
| `LLM_TIMEOUT_MS` | 请求超时（毫秒）/ Request timeout (ms) |
| `MAIN_MODEL_NAME` | 主模型，用于复杂多步推理 / Main model for complex multi-step reasoning |
| `MAIN_MODEL_*` | 主模型配套参数（上下文窗口、温度、推理开关、`max_tokens` 等）/ Companion params for the main model (context, temperature, reasoning, `max_tokens`, etc.) |
| `MEDIUM_MODEL_NAME` | 中等模型，用于结构化决策等中等复杂度任务 / Medium model for structured decisions and moderate-complexity tasks |
| `MEDIUM_MODEL_*` | 中等模型配套参数 / Companion params for the medium model |
| `FAST_MODEL_NAME` | 快速模型，用于分类、校验等简单任务 / Fast model for classification, validation, and simple tasks |
| `FAST_MODEL_*` | 快速模型配套参数 / Companion params for the fast model |

#### 2. Agent 运行参数 | Agent Runtime (`agent_configs.json`)

| 参数 Parameter | 默认值 Default | 说明 Description                                                                                                        |
|-----------|---------|-----------------------------------------------------------------------------------------------------------------------|
| `SIMULATOR_PATH` | `" "` | **如使用 TECoSim 必须设置** — 仿真器可执行文件路径 / **Must set** if using TECoSim                                                     |
| `BASH_PATH` | `"bash"` | **GNU Bash** 的路径（不支持 cmd/pwsh，见下文）/ Path to **GNU Bash** (cmd/pwsh not supported)                                     |
| `RIPGREP_PATH` | `"rg"` | `ripgrep` 可执行文件路径 / Path to `ripgrep` executable                                                                      |
| `WEB_SEARCH_BACKEND` | `" "` | 网络搜索后端，可选：[`Exa`](https://exa.ai/)、[`Tavily`](https://www.tavily.com/)、[`Linkup`](https://www.linkup.so/)、`DDGS` / Set to enable web search |
| `WEB_SEARCH_API_KEY` | `" "` | 网络搜索 API Key / API key for your web search backend                                                                    |

**`BASH_PATH` 必须指向 GNU Bash**（不可用 `cmd`, `PowerShell` etc.,）。Agent 通过 `bash -c` 执行命令，并内置基于 Bash 语义的风险检测引擎。Windows操作系统可使用`git bash`。
**`BASH_PATH` must point to GNU Bash** (not `cmd`, `PowerShell` etc.,). The agent executes commands via `bash -c` with Bash-semantics-based risk detection. For Windows OS, please use `git bash`.

> **⚠️ 安全建议** — Agent 可通过 `bash` 执行任意系统命令，风险检测并非绝对可靠。强烈建议在沙箱环境（Docker/VM/隔离服务器）中以最小权限账户运行，并用 `/readonlyAdd` 保护关键路径。
>
> **⚠️ Security Advisory** — The agent can execute arbitrary system commands via `bash`. Risk detection is not infallible. Run in a sandbox (Docker/VM/isolated server) with least-privilege account; use `/readonlyAdd` to protect critical paths.

**ripgrep** — `grep_file` 工具依赖 ripgrep（`rg`）。安装：`winget install BurntSushi.ripgrep.MSVC`（Win）/ `sudo apt install ripgrep`（Linux）/ `brew install ripgrep`（macOS）。或在 `agent_configs.json` 中设 `RIPGREP_PATH`。
**ripgrep** — the `grep_file` tool requires ripgrep (`rg`). Install via your package manager, or set `RIPGREP_PATH` in `agent_configs.json`.

`DDGS`：无需 API Key，[`Exa`](https://exa.ai/)、[`Tavily`](https://www.tavily.com/)、[`Linkup`](https://www.linkup.so/)：需注册账号获取 API Key 后填入 `WEB_SEARCH_API_KEY` /
`DDGS`: No API key required, [`Exa`](https://exa.ai/), [`Tavily`](https://www.tavily.com/), [`Linkup`](https://www.linkup.so/): Requires account registration and API key in `WEB_SEARCH_API_KEY`


> 完整参数列表请参阅[配置文档](./doc/configuration.md) | See [Configuration Reference](./doc/configuration.md) for all available parameters.

### 首次启动 | First Launch

```bash
# 预构建 exe（Windows）| Pre-built exe (Windows)
TECoSimAgent.exe

# 源码运行 | Source
python -m src.main
```

加载完毕后即可在输入框下达指令，开始你的使用 Once loaded, type your instructions in the prompt and start your first usage.

## 基本使用 | Basic Usage

### 命令行参数 | CLI Arguments

```bash
# 预构建 exe（Windows）| Pre-built exe (Windows)
TECoSimAgent.exe                           # 启动Agent / Launch agent
TECoSimAgent.exe -l                        # 启用开发者日志 / Launch with developer logs
TECoSimAgent.exe -r <UUID>                 # 恢复指定会话 / Resume a session
TECoSimAgent.exe -wc                       # 启用微信机器人模式 / Enable WeChat Bot mode
TECoSimAgent.exe --override_prompts        # 覆盖默认系统提示词 / Override default system prompts
TECoSimAgent.exe --notools                 # 禁用工具 / Disable agent tools
TECoSimAgent.exe --nosimtools              # 禁用TECoSim仿真工具 / Disable TECoSim simulation tools
TECoSimAgent.exe --nocrons                 # 禁用定时任务 / Disable cron tasks
TECoSimAgent.exe --noskills                # 禁用技能 / Disable skills
TECoSimAgent.exe --nomcps                  # 禁用MCP / Disable MCPs
TECoSimAgent.exe --noinsert                # 禁用忙碌期消息插入 / Disable busy-phase message insert
TECoSimAgent.exe --dangerously_allow_all   # ⚠️ 允许所有权限（危险！） / Allow all permissions (dangerous!)

# 源码运行（Linux/macOS/Windows）| Source (Linux/macOS/Windows)
python -m src.main                         # 启动Agent / Launch agent
python -m src.main -l                      # 启用开发者日志 / Launch with developer logs
python -m src.main -r <UUID>               # 恢复指定会话 / Resume a session
python -m src.main -wc                     # 启用微信机器人模式 / Enable WeChat Bot mode
python -m src.main --override_prompts      # 覆盖默认系统提示词 / Override default system prompts
python -m src.main --notools               # 禁用工具 / Disable agent tools
python -m src.main --nosimtools            # 禁用TECoSim仿真工具 / Disable TECoSim simulation tools
python -m src.main --nocrons               # 禁用定时任务 / Disable cron tasks
python -m src.main --noskills              # 禁用技能 / Disable skills
python -m src.main --nomcps                # 禁用MCP / Disable MCPs
python -m src.main --noinsert              # 禁用忙碌期消息插入 / Disable busy-phase message insert
python -m src.main --dangerously_allow_all # ⚠️ 允许所有权限 （危险！） / Allow all permissions (dangerous!)
```

> **自定义系统提示词**： 启用 `--override_prompts` 参数时，agent的系统提示词将会被 `./config/override_prompts.json` 中的相关定义覆盖，可编辑该文件以自定义系统提示词
> 
> **Custom System Prompts**: When `--override_prompts` is enabled, the agent's system prompts will be overridden by definitions in `./config/override_prompts.json` — edit that file to customize system prompts.

### 子命令 | Sub-commands

```bash
# 预构建 exe（Windows）| Pre-built exe (Windows)
TECoSimAgent.exe session list                # 列出所有会话 / List all sessions
TECoSimAgent.exe session fork <UUID>         # 分叉指定会话 / Fork a session
TECoSimAgent.exe session remove <UUID>       # 删除指定会话 / Remove a session
TECoSimAgent.exe cron list                   # 列出持久化定时任务 / List durable cron tasks
TECoSimAgent.exe cron remove <ID>            # 删除持久化定时任务 / Remove a durable cron task
TECoSimAgent.exe skill list                  # 列出所有可用技能 / List all available skills
TECoSimAgent.exe mcp list                    # 列出所有 MCP 服务器 / List all MCP servers
TECoSimAgent.exe mcp add <name> <type> <params>  # 添加 MCP 服务器 / Add an MCP server
TECoSimAgent.exe mcp toggle <name>           # 启用/禁用 MCP 服务器 / Enable/disable an MCP server
TECoSimAgent.exe mcp remove <name>           # 移除 MCP 服务器 / Remove an MCP server

# 源码运行（Linux/macOS/Windows）| Source (Linux/macOS/Windows)
python -m src.main session list              # 列出所有会话 / List all sessions
python -m src.main session fork <UUID>       # 分叉指定会话 / Fork a session
python -m src.main session remove <UUID>     # 删除指定会话 / Remove a session
python -m src.main cron list                 # 列出持久化定时任务 / List durable cron tasks
python -m src.main cron remove <ID>          # 删除持久化定时任务 / Remove a durable cron task
python -m src.main skill list                # 列出所有可用技能 / List all available skills
python -m src.main mcp list                  # 列出所有 MCP 服务器 / List all MCP servers
python -m src.main mcp add <name> <type> <params>  # 添加 MCP 服务器 / Add an MCP server
python -m src.main mcp toggle <name>         # 启用/禁用 MCP 服务器 / Enable/disable an MCP server
python -m src.main mcp remove <name>         # 移除 MCP 服务器 / Remove an MCP server
```

### 内建命令 | Built-in Commands

在 Agent 交互界面中，所有命令以 `/` 开头：
All commands start with `/` in the agent interaction interface:

| 命令 Command | 功能 Description |
|---------|-------------|
| `/help` | 查看所有可用命令 / Show all available commands |
| `/designList` | 查询设计列表 / Query design list |
| `/runList` | 查询仿真运行记录 / Query simulation run records |
| `/context` | 查看 Token 用量与上下文统计 / View token usage and context stats |
| `/regen` | 从最后一条用户输入后重新生成回复 / Regenerate the latest round after user's last input |
| `/rewind` | 丢弃最后一轮回复，并将用户上一条输入回填到输入框重新编辑 / Discard the last round of response and re-edit user's last input in the prompt |
| `/pop <COUNT>` | 弹出最近 N 条消息（仅限高级用户，可能破坏上下文）/ Pop latest N messages (advanced only, may damage context) |
| `/freadList` | 查看所有已读文件 / View all read files |
| `/webCacheList` | 查看缓存的 URL / View cached URLs |
| `/wechatCDNList` | 查看微信机器人 CDN 媒体统计（图片/视频/语音/文件）/ View WeChat bot CDN media stats (image/video/voice/file) |
| `/sessionList` | 查看所有会话 / View all sessions |
| `/sessionRemove <UUID>` | 删除指定会话 / Remove a session |
| `/sessionFork` | 将当前会话分叉为新会话（新 UUID）/ Fork current session as a new session with new UUID |
| `/readonlyList` | 查看只读路径 / View read-only paths |
| `/readonlyAdd <PATH> [PATH...]` | 添加只读路径 / Add read-only paths |
| `/readonlyRemove <idx> [idx...]` | 移除只读路径 / Remove read-only paths |
| `/permissionList` | 查看权限配置 / View permission configs |
| `/permissionToggle <NAME>` | 切换权限开关 / Toggle a permission |
| `/skillList` | 列出可用技能 / List available skills |
| `/skillsLoaded` | 列出已加载技能 / List loaded skills |
| `/<skill_name>` | 手动加载技能 / Manually load a skill |
| `/mcpList` | 查看 MCP 信息 / View MCP information |
| `/cronList` | 查看定时任务列表 / View cron task list |
| `/cronRemove <ID>` | 删除定时任务 / Remove a cron task |
| `/taskList` | 查看未归档的 Agent 任务 / List non-archived agent tasks |
| `/taskListAll` | 查看所有历史的 Agent 任务 / List all history agent tasks |
| `/agentList` | 查看所有子Agent（活跃和已归档）/ List all subagents (active and archived) |
| `/updateTitle` | 用 LLM 自动更新当前会话标题 / Auto-update current session title with LLM |
| `/setTitle <TITLE>` | 手动设置当前会话标题 / Manually set current session title |

---

## 忙碌期消息插入 | Busy-Phase Message Insert

在 LLM 请求、工具执行与流式渲染期间，终端底部会显示一个常驻输入条（insert bar），用户可随时打字并在 Enter 后提交；消息以 `<cli_insert>` 标签在**下一个 LLM 请求边界**自动注入，无需等待当前轮结束。空闲期打字中的草稿会自动预填到输入框继续编辑。

During LLM requests, tool execution and streaming, a persistent input bar is shown at the bottom of the terminal. Type anytime and press Enter to submit; the message is auto-injected at the **next LLM request boundary** (wrapped in `<cli_insert>`) without waiting for the current round to finish. A draft typed during busy phases is pre-filled into the prompt for continued editing when idle.

**按键 | Key Bindings**

| 键 Key | 行为 Behavior |
|---------|-------------|
| 可打印字符 / Printable chars | 追加到草稿 / Append to draft |
| `Backspace` | 删除草稿末尾字符（CJK/emoji 安全）/ Delete last char (CJK/emoji safe) |
| `Shift+Tab` | 插入换行（多行草稿）/ Insert newline (multi-line draft) |
| `Enter` | 提交草稿并入队 / Submit draft to queue |
| `Esc` | 清空草稿（放弃）/ Discard draft |
| `Ctrl+C` | 草稿非空 → 清空草稿；草稿为空 → 取消当前操作 / Draft non-empty → clear draft; empty → cancel current operation |

**说明 | Notes**

- 忙碌期提交的消息以 `/` 开头会被**忽略**（忙碌期无命令补全）/ Messages starting with `/` are **dropped** during busy phases (no command completion available)
- 中文输入使用系统 IME 候选窗（无行内拼音预览）/ Chinese input uses the OS IME candidate window (no inline pinyin preview)
- 权限弹窗、提问等模态 TUI 期间输入条暂停，不会串键 / The input bar pauses during modal TUIs (permission, question, etc.) — no key conflicts
- 使用 `--noinsert` 可完全禁用该功能 / Use `--noinsert` to fully disable this feature

---

## 微信集成 | WeChat Integration

通过 CLI 参数 `-wc` / `--wechat` 启用微信机器人模式，使用微信消息与 Agent 交互：
Enable WeChat Bot mode via `-wc` / `--wechat` to interact with the agent through WeChat messages:

**首次登录 | First Login**

```
# 预构建 exe（Windows）| Pre-built exe (Windows)
TECoSimAgent.exe -wc

# 源码运行 | Source
python -m src.main -wc
```

启动后终端会显示二维码链接，使用微信扫码确认登录。若服务器要求配对验证码，终端会提示输入手机上的验证码。登录凭证保存于 `./config/wechat_bot_cred.json`，下次启动自动恢复，无需重复扫码。
After launch, a QR code link is shown in the terminal — scan it with WeChat to confirm login. If the server requires a pairing code, the terminal prompts you to enter the code from your phone. Credentials are saved to `./config/wechat_bot_cred.json` and auto-restored on subsequent launches.

**行为特性 | Behavior**

| 特性 Feature | 说明 Description                                                                                                                                                                                                                                 |
|-------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| 用户绑定 User Binding | 首个发送消息的用户自动绑定，建立独占会话；其他用户消息被自动拒绝并回复提示 / First user auto-bound — exclusive session; other users blocked with auto-reply                                                                                                                         |
| 多模态消息 Multimodal Messaging | 支持接收文字、语音（服务器 ASR 转写为文本）、图片、视频、文件。可主动发送媒体与文件（通过 `wechat_send_file` 工具）/ Receive text, voice (server ASR), images, video, files. Can send media and file proactively via `wechat_send_file` tool                                                          |
| 监听 TUI Listen TUI | 启动后 Agent 进入强制监听模式（仅 Ctrl+C 退出），确保第一时间捕获微信消息 / Agent enters mandatory listen mode (only Ctrl+C exits) to capture WeChat messages immediately                                                                                                   |
| 权限隔离 Permission Isolation | 微信模式下主 Agent 权限被 `WECHAT_BOT_PERMISSION` 完全覆盖，与终端模式独立配置 / Main agent permissions fully overridden by `WECHAT_BOT_PERMISSION`, independent from terminal mode                                                                                   |
| 工具执行中交互 Mid-Tool Interaction | 工具调用期间 Agent 可向微信发送中间回复，用户也可随时发送新消息并获得及时响应，无需等待本轮工具调用全部完成 / Agent can send intermediate WeChat replies during tool calls; users can also send messages mid-execution and receive a timely response without waiting for all tool calls to finish |
| CDN 缓存 CDN Cache | 接收的媒体文件缓存跟随会话持久化，恢复同一会话时避免重复下载 / Media cache is persisted with the session — no re-download when resuming the same session                                                                                                                     |

如有权限修改需要，微信机器人模式下的全部权限定义在 `./config/agent_configs.json` 中的 `WECHAT_BOT_PERMISSION` 字段中。
All WeChat Bot permissions are defined in `WECHAT_BOT_PERMISSION` inside `./config/agent_configs.json` — modify there to adjust access.

> **注意：** 当前微信 SDK 存在较多限制（如引用消息无正文/媒体、无法获取 bot 发出的 `message_id` 等），具体行为与已知问题详见 [微信接入行为](doc/wechat_behavior.md)。
> 
> **Note：** The current WeChat SDK has notable limitations (e.g. quoted messages lack text/media, bot outgoing `message_id` not obtainable); see [WeChat Behavior](doc/wechat_behavior.md) for details and known issues.

---

## 多Agent协作 | Subagent Coordination

Agent 支持通过 `spawn_agent` 工具并发启动多个专业化子Agent，实现任务的并行分解与异步执行。每个子Agent类型拥有不同的工具集与权限预设：
The agent supports concurrent subagent spawning via `spawn_agent` for parallel task decomposition. Each subagent type has a distinct toolset and permission preset:

| Agent 类型 Type | 工具集 Toolset | 能力 Capability |
|----------------|---------------|----------------|
| `explorer` | 探索工具 + 任务工具 / Explore tools + task tools | 代码探索、文件搜索、网页获取、Bash 执行 / Code exploration, file search, web fetch, Bash execution |
| `worker` | 全工具集（排除问答与定时任务）/ Full toolset (exclude ask question & cron) | 通用任务执行 / General-purpose task execution |
| `scheduler` | 任务工具 + 探索工具 / Task tools + explore tools | 共享任务看板，负责任务分解与依赖规划 / Shared scoreboard for task decomposition & planning |

子Agent 支持**前台**（阻塞等待所有子Agent完成后汇总结果）和**后台**（异步运行，完成时通过监听 TUI 自动递交结果作为用户消息）两种模式。主 Agent 在一轮中可以同时启动多个不同类型的前台和后台子Agent。
Subagents support **foreground** (blocking — waits for all spawned agents, returns aggregated results) and **background** (async — completion detected by listen TUI, results injected as user messages) modes. The main agent can launch multiple foreground and background subagents of different types in a single round.

---

## 仿真管理 | Simulation Management

Agent 集成了 TECoSim 仿真器的完整工作流管理，支持以下操作：
The agent integrates full TECoSim simulator workflow management:

| 操作 Operation | 说明 Description |
|---------------|------------------|
| `check_simulator` | 检查仿真器是否可用 / Check if simulator is available |
| `init_design` | 从默认模板创建新面板设计 / Create a new panel design from default template |
| `fork_design` | 从已有设计复制出新的设计分支 / Fork a new design branch by copying an existing design |
| `modify_design` | 修改设计：在同一设计下分配新修订，配置拷入 scratchpad 供编辑 / Modify a design: allocate a new revision under the same design and copy the configs into a scratchpad for editing |
| `submit_design` | 提交修改修订：校验配置完备性后拷入正式目录并置为就绪 / Submit an editing revision: check config completeness, copy into the formal folder and mark it ready |
| `query_design` | 查询设计列表与修订历史 / Query design list and revision history |
| `launch_sim` | 启动仿真运行（需指定 `video_in_path` 与 `cuda_device`）/ Launch a simulation run (requires `video_in_path` and `cuda_device`) |
| `query_run` | 查询仿真运行记录 / Query simulation run records |
| `read_log` | 读取仿真器完整日志或 stderr 日志 / Read the simulator log or stderr log |

`read_log` 的 `log_type` 取值：`simulator`（仿真器完整日志，推荐）、`stderr`（FFmpeg/abort/异常信息）。
`read_log` accepts `log_type`: `simulator` (complete simulator log, recommended) or `stderr` (FFmpeg/abort/exception messages).

> `launch_sim` 通过 `--log-file <run>/simulator.log` 让仿真器直接写入 run 目录，需要仿真器版本支持该参数。
> `launch_sim` passes `--log-file <run>/simulator.log` so the simulator writes directly into the run folder; the simulator must support this option.

每次运行会在 `session/<uuid>/run<id>/` 下生成独立的运行工作区：`run.json`、设计配置快照、`data/`、`video/`、`simulator.log`、`stderr.log`。`video_out_path` 固定为 `run<id>/video/output.mp4`，`data_path` 固定为 `run<id>/data/`。`run.json` 不再属于 design：design 目录只保存模型/面板/仿真等配置，run.json 在每次启动时按 `video_in_path`、`cuda_device` 生成。
Each run creates an isolated workspace under `session/<uuid>/run<id>/`: `run.json`, a design-config snapshot, `data/`, `video/`, `simulator.log`, and `stderr.log`. `video_out_path` is fixed to `run<id>/video/output.mp4`, and `data_path` is fixed to `run<id>/data/`. `run.json` is no longer part of a design: design folders only hold model/panel/simulation configs, while `run.json` is generated per launch from `video_in_path` and `cuda_device`.

在 Agent 交互界面中，也可通过内建命令快速查询：
Inside the agent interface, use built-in commands for quick queries:
- `/designList` — 列出所有设计 / List all designs
- `/runList` — 列出所有仿真运行 / List all simulation runs

---

## 项目结构 | Project Structure

```
TECoSimAgent/
├── src/
│   ├── main.py                  # 入口与主循环 / Entry point & agent loop
│   ├── constants.py             # 全局常量与默认参数 / All global constants & defaults
│   ├── agent/
│   │   ├── subagent.py          # 子Agent核心（初始化/运行/输出）/ Subagent core (init, run, results)
│   │   └── agent_types.py       # 子Agent状态枚举与进度数据类 / Agent status enum & progress dataclass
│   ├── context/
│   │   ├── agent_context.py     # 集中式Agent状态管理 / Central agent state management
│   │   ├── prompt.py            # 提示词组装与LLM响应处理 / Prompt assembly & LLM response handling
│   │   └── session.py           # 会话持久化管理 / Session persistence management
│   ├── tool/
│   │   ├── tool_def.py          # 工具定义与实现 / Tool definitions & implementations
│   │   ├── tool_execute.py      # 工具执行调度器（含子Agent spawn）/ Tool dispatcher (incl. subagent spawn)
│   │   ├── tool_dispatch.py     # 工具调用分发（call_tools）/ Tool call dispatch
│   │   ├── wechat_support.py    # 微信桥接（登录/长轮询/消息管道/媒体缓存/回复）/ WeChat bridge (login, long-poll, message queue, media cache, reply)
│   │   ├── simulator_support.py # 设计/运行管理与仿真器启动 / Design/run management & simulator launch
│   │   ├── simulator_param.py   # 仿真器配置参数类型定义 / Simulator configuration TypedDicts
│   │   ├── file_io_support.py   # 文件读写编辑支持 / File read/write/edit support
│   │   ├── file_filter_support.py  # 文件通配/内容搜索 / Glob/grep file search
│   │   ├── bash_support.py      # Bash 命令执行与风险检测 / Bash execution & risk evaluation
│   │   ├── ask_question.py      # 结构化提问工具 / Structured question asking
│   │   ├── ask_permission.py    # 权限请求 TUI / Permission request TUI
│   │   ├── web_support.py       # 网页获取与网络搜索 / Web fetch & search support
│   │   ├── cron_support.py      # 定时任务管理 / Cron task management
│   │   ├── skills_support.py    # 技能框架支持 / Skill framework support
│   │   ├── summarize_support.py # 会话摘要支持 / Session summarization support
│   │   ├── mcps_support.py      # MCP 工具路由 / MCP tool router
│   │   └── scoreboard.py        # 多Agent任务看板 / Task board for multi-agent coordination
│   ├── wechat/
│   │   ├── __init__.py          # 微信 Bot SDK 包（基于 wechatbot-sdk）/ WeChat Bot SDK package (based on wechatbot-sdk)
│   │   ├── client.py            # WeChatBot 编排层 / WeChatBot orchestrator
│   │   ├── auth.py              # QR 登录流程与凭证持久化 / QR login flow & credential persistence
│   │   ├── protocol.py          # iLink API HTTP 调用 / iLink API low-level HTTP client
│   │   ├── types.py             # 数据类型定义（IncomingMessage, CDNMedia 等）/ Dataclass types (IncomingMessage, CDNMedia, etc.)
│   │   ├── crypto.py            # AES-128-ECB 加解密 / AES-128-ECB encrypt/decrypt
│   │   └── errors.py            # 错误类型体系 / Error hierarchy
│   └── utility/
│       ├── basic_utils.py       # 共享工具函数 / Shared utilities (config, platform, markdown)
│       ├── input_thread.py      # 忙碌期后台输入线程（草稿/消息队列/Ctrl+C 转发）/ Busy-phase background input thread (draft, msg queue, Ctrl+C forwarding)
│       ├── process_kill.py      # 跨平台进程树管理（整树终止）/ Cross-platform process tree management (whole-tree kill)
│       ├── command.py           # 内建命令系统 / Built-in command system
│       ├── cli_args.py          # 命令行参数解析 / CLI argument parsing
│       ├── sys_logger.py        # 日志系统 / Logging system
│       ├── client.py            # LLM 客户端封装 / LLM client wrapper
│       ├── ui_info.py           # TUI 组件 / TUI components (spinner, gradients, prompts)
│       └── agent_listen.py      # 监听TUI（cron/后台Agent/任务/微信监控）/ Listening TUI for cron, background agents, tasks, WeChat
├── config/
│   ├── api_configs.json         # API 连接配置 / API connection configuration
│   ├── agent_configs.json       # Agent 运行参数 / Agent runtime parameters
│   ├── override_prompts.json    # 覆盖式系统提示词 / Override system prompts
│   └── wechat_bot_cred.json     # 微信登录凭证（自动生成）/ WeChat login credentials (auto-generated)
├── skills/                      # 技能定义（每个技能一个子文件夹）/ Skill definitions
├── mcps/
│   ├── mcps_configs.json        # MCP 服务器配置 / MCP server configuration
│   └── sources/                 # MCP 源文件 / MCP source files
├── session/                     # 会话持久化 / Session persistence
├── cron/                        # 持久化定时任务 / Durable cron task persistence
├── log/                         # 日志文件 / Log files
├── doc/                         # 文档 / Documentation
│   ├── img/                     # 图片资源 / Image resources
│   ├── configuration.md         # 完整配置参数参考 / Full configuration reference
│   ├── constants_reference.md   # constants.py 完整参考 / Complete constants.py reference
│   ├── mcp_skills_setup.md      # MCP 与 Skills 详细设置指南 / MCP & Skills detailed setup guide
│   ├── rich_pitfalls.md         # Rich 库开发注意事项 / Rich development pitfalls
│   ├── wechat_behavior.md       # 微信机器人行为与限制 / WeChat bot behavior & limitations
│   └── ref/                     # 对比研究与参考系统提示词 / Comparison research & reference system prompts
│       ├── shell_comparison.md  # Shell/Bash 命令实现对比 / Shell command implementation comparison
│       ├── subagent_comparison.md  # Subagent 架构对比分析 / Subagent architecture comparison
│       ├── task_comparison.md   # 任务管理机制对比研究 / Task management comparison
│       ├── Claude Code CLI/     # Claude Code CLI 参考材料 / Claude Code CLI reference files
│       ├── Codex CLI/           # Codex CLI 参考材料 / Codex CLI reference files
│       ├── CodeWhale/           # CodeWhale 参考材料 / CodeWhale reference files
│       └── DeepSeek Harness/    # DeepSeek Harness 参考材料 / DeepSeek Harness reference files
├── test/                        # 单元测试 / Unit tests
└── requirements.txt
```

---

## 相关文档 | References

- [配置参数参考 | Configuration Reference](./doc/configuration.md) — `api_configs.json` & `agent_configs.json` 完整参数说明 / All parameter descriptions
- [常量参考 | Constants Reference](./doc/constants_reference.md) — `constants.py` 完整参考：工具名称、Bash风险等级、UI配置等 / Tool names, bash risk levels, UI configs, etc.
- [MCP 与 Skills 设置指南 | MCP & Skills Setup Guide](./doc/mcp_skills_setup.md) — MCP 服务器与技能详细设置指南 / Detailed setup guide for MCP servers and skills
- [Rich 开发注意事项 | Rich Development Pitfalls](./doc/rich_pitfalls.md) — 终端 TUI 预览功能开发中遇到的 Rich 库关键问题与解决方案 / Key issues and solutions when developing TUI preview features with the Rich library
- [微信机器人行为与限制 | WeChat Bot Behavior & Limitations](./doc/wechat_behavior.md) — 微信 SDK 集成中的行为细节、已知限制与处理方法 / Behavioral details, known limitations, and workarounds for the WeChat SDK integration

## 延伸阅读 | Further Reading

- [Shell 命令实现对比 | Shell Command Comparison](./doc/ref/shell_comparison.md) — 五款 Agent 项目（Claude Code · CodeWhale · Codex · OpenCode · deepseek-harness）Bash/Shell 命令实现横向对比 / Horizontal comparison of Bash/Shell command implementation across five agent projects
- [任务管理机制对比研究 | Task Management Comparison](doc/ref/task_comparison.md) — 主流 coding agent 任务管理机制横向对比与设计参考 / Horizontal comparison of task management across major coding agents
- [Subagent 架构对比分析 | Subagent Architecture Comparison](doc/ref/subagent_comparison.md) — Claude Code · CodeWhale · Codex · OpenCode Agent 架构深度对比 / In-depth comparison of subagent/task architectures across coding agents
- [DSH 动态工作流分析 | DSH Dynamic Workflow Mechanism](doc/ref/dsh_workflow.md) — deepseek-harness的动态工作流机制分析 / Analysis of deepseek-harness's dynamic workflow mechanism

## 致谢 | Acknowledgement

- [isinglch@github](https://github.com/isinglch) — 帮助发现并定位项目中的 Bug，参与了功能测试与验证工作 / Helped identify and locate bugs, participated in feature testing and verification
