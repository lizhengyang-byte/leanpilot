# 变更记录

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)，格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/)。

## [0.2.0] - 2026-12-27

Lean 工具层：智能体可直接看见证明状态，不再只靠整文件 `lake build`。仍为零第三方依赖，仅用 Python 标准库。

### 新增

- **五个 Lean 工具**（`leanpilot/tools/lean.py`）
  - `lean_build`：封装 `lake build [targets]`，解析错误 / 警告（含多行消息合并）并回传结构化摘要；识别「未配置 defaultTargets 导致 Nothing to build」的假成功
  - `lean_check`：`lake env lean <file>`（无工程时 `lean <file>`），只查单文件，快于整工程构建
  - `lean_diagnostics`：经 Lean 语言服务器取单文件实时诊断（错误 / 警告 / 信息，带行列号）
  - `lean_goal`：取指定位置（1 起始行、列）的证明目标，返回 `case … ⊢ …` 文本
  - `lean_step`：把一行 tactic 临时插入指定行之后试跑（缩进跟随该行，行尾为 `by` 时多缩进 2 格），返回执行后的剩余目标与新增诊断，不写回原文件
- **Lean LSP 客户端**（`leanpilot/lean_lsp.py`）
  - 自动选择 `lake env lean --server` 或 `lean --server`，经 stdin/stdout 走 JSON-RPC
  - 处理 `textDocument/publishDiagnostics`、`$/lean/fileProgress`、`$/lean/plainGoal`；按文件内容哈希复用会话，按项目根目录缓存进程，退出时自动关闭
  - 自动在 PATH 与 `~/.elan/bin` 中查找 `lean` / `lake`
- **系统提示词**：补充 Lean 工具说明与标准流程（read → edit → lean_step → lean_check / lean_build）
- **确认闸门**：`lean_build`、`lean_check` 与 write / edit / bash 同列，交互模式需确认
- **测试**：新增 12 项 Lean 测试（解析单测 + 真实 Lean 4 集成测试，未安装 Lean 自动跳过）；总计 59 项

### 验证

- 云主机 elan 安装 Lean 4 v4.37.1，真实 Lake 工程跑通全部 5 个工具
- DeepSeek（`deepseek-flash`）端到端消 sorry：模型自行 `read` → `lean_step` 试跑 `exact Nat.add_comm a b` → `edit` → `lean_check` 通过（错误 0、警告 0），用量 输入 13368 / 输出 350 tokens

## [0.1.1] - 2026-12-27

### 新增

- 每轮结束后显示 token 用量（本轮与累计的输入 / 输出），便于控制费用
- `/clear` 同时重置用量统计

### 变更

- 模型客户端解析响应中的 `usage` 字段（OpenAI 兼容 `prompt_tokens` / `completion_tokens`，Anthropic `input_tokens` / `output_tokens`）
- DeepSeek 真机联调通过：OpenAI 兼容端点与 Anthropic 兼容端点均能完成工具调用循环（deepseek-flash）

## [0.1.0] - 2026-12-27

首个版本：自研终端 AI 编程智能体内核。

### 新增

- **工具层（六个）**
  - `read`：带行号读取文本文件，支持 `offset` / `limit` 分页，目录可列项
  - `write`：新建或整文件覆盖，自动创建父目录
  - `edit`：精确字符串替换，默认要求唯一匹配，支持 `replace_all`
  - `bash`：POSIX 用 `bash -c`，Windows 用 `powershell -Command`；合并输出与退出码，超时终止，超长输出首尾保留
  - `web_search`：Tavily → Brave → DuckDuckGo → 必应 自动降级
  - `web_fetch`：网页正文抽取（去脚本样式、块级换行、gzip 解压、截断保护）
- **模型层**
  - OpenAI 兼容 `/chat/completions` 客户端
  - Anthropic `/v1/messages` 客户端（含工具调用与 `tool_result` 消息合并）
  - 运行时零第三方依赖
- **智能体核心**
  - 工具调用循环、最大步数保护、未知工具与非法参数容错回传
  - 历史过长时自动压缩早期过长工具输出
- **命令行**
  - 交互模式：`/clear`、`/help`、`/exit`，`write` / `edit` / `bash` 逐项确认，`-y` 跳过
  - 单次模式：`leanpilot -p "任务"`
  - 配置：命令行参数 > 环境变量 > `~/.leanpilot/config.json`；按 `ANTHROPIC_API_KEY` / `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` 自动探测
- **测试**：43 项单元测试 + 端到端冒烟测试（本地假模型服务跑通完整工具循环）
