# 变更记录

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)，格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/)。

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