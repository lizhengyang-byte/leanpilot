# LeanPilot

**自研终端 AI 编程智能体，面向 Lean 4 形式化证明。**

从零编写，不基于任何现有 Coding Agent 框架或扩展包；运行时零第三方依赖（只用 Python 标准库）。

当前版本 **v0.1.1**：先把内核做简单、做扎实——文件读写改、终端执行、联网检索，共六个工具。

## 特性

- **六个内置工具**：`read` / `write` / `edit` / `bash` / `web_search` / `web_fetch`
- **双接口**：OpenAI 兼容（`/chat/completions`，适用 DeepSeek、通义、Kimi、GLM、vLLM 等）与 Anthropic（`/v1/messages`）
- **跨平台终端**：Linux / macOS 用 `bash`，Windows PowerShell 下自动改用 `powershell -Command`
- **安全确认**：交互模式下 `write` / `edit` / `bash` 逐项询问；`-y` 跳过
- **用量可见**：每轮结束显示本轮与累计 token 用量，便于控制费用
- **上下文保护**：单个工具结果硬截断；历史过长时自动压缩最早的过长工具输出
- **联网检索可降级**：`web_search` 按 Tavily → Brave → DuckDuckGo → 必应 顺序自动尝试，无密钥也能用；`web_fetch` 抽取网页正文纯文本

## 安装

要求 Python ≥ 3.10。

```bash
git clone https://github.com/lizhengyang-byte/leanpilot.git
cd leanpilot
pip install .
```

或免安装直接运行：

```bash
python -m leanpilot --version
```

## 配置

任选一种方式提供模型密钥，优先级：命令行参数 > 环境变量 > `~/.leanpilot/config.json`。

### 方式一：环境变量（推荐）

```powershell
# DeepSeek / OpenAI / Anthropic 按密钥自动识别
$env:DEEPSEEK_API_KEY = "sk-..."
# 或：$env:OPENAI_API_KEY / $env:ANTHROPIC_API_KEY

# 任意 OpenAI 兼容服务
$env:LEANPILOT_API_KEY  = "sk-..."
$env:LEANPILOT_BASE_URL = "https://api.deepseek.com/v1"
$env:LEANPILOT_MODEL    = "deepseek-chat"
```

```bash
export DEEPSEEK_API_KEY="sk-..."
```

| 环境变量 | 作用 |
|---|---|
| `LEANPILOT_PROVIDER` | `openai`（OpenAI 兼容，默认）或 `anthropic` |
| `LEANPILOT_API_KEY` | 通用密钥 |
| `LEANPILOT_BASE_URL` | 接口基础地址 |
| `LEANPILOT_MODEL` | 模型名 |
| `ANTHROPIC_API_KEY` / `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` | 按厂商自动探测 |
| `TAVILY_API_KEY` / `BRAVE_SEARCH_API_KEY` | 可选，提升搜索质量（没有则走免密钥解析） |

### 方式二：配置文件 `~/.leanpilot/config.json`

```json
{
  "provider": "openai",
  "api_key": "sk-...",
  "base_url": "https://api.deepseek.com/v1",
  "model": "deepseek-chat",
  "max_steps": 30,
  "timeout": 300
}
```

## 使用

交互模式（推荐）：

```
$ leanpilot
LeanPilot v0.1.1 · 自研终端 AI 编程智能体（Lean 4 形式化证明）
模型 deepseek-chat · 工作目录 D:\lean-demo
› 读一下 Demo.lean，把最后那个 sorry 补上，然后 lake build 验证
```

单次执行（适合脚本 / 自动化）：

```
leanpilot -p "在 demo 目录新建 hello.txt 写入 hello，并读回来确认"
```

每轮结束会打印一行 token 用量：`tokens：本轮 输入 N / 输出 M；累计 输入 X / 输出 Y`。

常用参数：

| 参数 | 说明 |
|---|---|
| `-p, --print TASK` | 单次执行，跑完即退出（非交互环境下不请求确认） |
| `-y, --yes` | 交互模式下不逐项确认 |
| `--model` / `--base-url` / `--api-key` / `--provider` | 临时覆盖配置 |
| `--max-steps N` | 单轮最多调用模型的次数，默认 30 |
| `--max-tokens N` | 单次回复的最大 token 数 |

交互模式内置命令：`/clear` 清空上下文与用量统计，`/help` 帮助，`/exit` 退出（或 `Ctrl-D`）。

## 内置工具

| 工具 | 作用 | 要点 |
|---|---|---|
| `read` | 读文本文件 | 带行号；`offset` / `limit` 分页；目录则列目录项 |
| `write` | 新建或整文件覆盖 | 自动建父目录 |
| `edit` | 精确字符串替换 | `old_string` 须逐字一致且默认唯一；`replace_all=true` 全替换 |
| `bash` | 执行终端命令 | 合并输出 + 退出码；默认超时 120s，上限 600s；超长输出保留首尾 |
| `web_search` | 联网搜索 | 返回标题 / 链接 / 摘要，默认 5 条 |
| `web_fetch` | 抓取网页正文 | 去脚本样式，抽正文纯文本，默认 2 万字符 |

## 项目结构

```
leanpilot/
├── leanpilot/
│   ├── cli.py        命令行入口（交互 / 单次）
│   ├── config.py     配置加载与厂商探测
│   ├── llm.py        OpenAI 兼容 / Anthropic 客户端、消息格式转换
│   ├── agent.py      智能体主循环、历史压缩
│   ├── prompt.py     系统提示词
│   ├── ui.py         终端显示与确认询问
│   └── tools/
│       ├── __init__.py   工具注册表、确认闸门
│       ├── fs.py         read / write / edit
│       ├── bash.py       bash / PowerShell
│       └── web.py        web_search / web_fetch
├── tests/            47 项单元测试 + 端到端冒烟测试
├── docs/ROADMAP.md   版本路线图
└── CHANGELOG.md      变更记录
```

## 测试

```bash
python -m unittest discover -s tests -v
```

端到端用例会本地起一个假的 OpenAI 兼容服务，子进程跑通「模型 → 工具调用 → 结果回灌 → 最终答复」全链路，不需要真实密钥。

## 路线图

- **v0.1（当前）** 内核：六工具 + 双接口 + 交互/单次两种模式 + token 用量显示
- **v0.2** Lean 工具层：`lean_goal`、`lean_diagnostics`、`lake build` 结构化摘要、单步 tactic 试跑
- **v0.3** 定理检索：本地 Mathlib 索引、Loogle、LeanSearch、状态搜索
- **v0.4** 论文检索：arXiv / Semantic Scholar，LaTeX 源解析，论文符号与 Mathlib 类型对照
- **v0.5** 长程编排：blueprint 蓝图、多角色分工、断点续传、独立验证门

详见 [docs/ROADMAP.md](docs/ROADMAP.md)。

## 版本管理

- 语义化版本（SemVer）：`MAJOR.MINOR.PATCH`，当前 `0.x` 阶段 MINOR 递增表示新增能力。
- 每个版本打 git tag（`v0.1.0` 起），变更写入 [CHANGELOG.md](CHANGELOG.md)。
- 提交信息用约定式前缀：`feat` / `fix` / `docs` / `test` / `chore` / `refactor`。

## 许可证

[MIT](LICENSE)