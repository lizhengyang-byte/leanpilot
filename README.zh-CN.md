<div align="center">
  <img src="docs/assets/logo.svg" alt="LeanPilot" width="620">
  <p><strong>自研终端 AI 智能体，面向 Lean 4 形式化证明。</strong><br>
  从零编写，不基于任何现有 Coding Agent 框架或扩展包；运行时<strong>零第三方依赖</strong>（只用 Python 标准库）。</p>
  <p>
    <a href="README.md">English</a> ·
    <a href="README.zh-CN.md">简体中文</a> ·
    <a href="README.ja.md">日本語</a> ·
    <a href="README.ko.md">한국어</a>
  </p>
  <p>
    <img src="https://img.shields.io/badge/version-v0.8.0-2f81f7?style=flat-square" alt="version">
    <img src="https://img.shields.io/badge/python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white" alt="python">
    <img src="https://img.shields.io/badge/runtime%20dependencies-0-3fb950?style=flat-square" alt="dependencies">
    <img src="https://img.shields.io/badge/tools-16-8957e5?style=flat-square" alt="tools">
    <img src="https://img.shields.io/badge/tests-129%20passed-3fb950?style=flat-square" alt="tests">
    <img src="https://img.shields.io/badge/license-MIT-f0b429?style=flat-square" alt="license">
  </p>
</div>

---

**LeanPilot** 是一个终端里直接运行的 AI 智能体，用做普通代码的方式做 Lean 4 形式化证明：你用自然语言说明目标，它读文件、查本地与联网资料、看证明目标、安全试跑 tactic、修改证明、跑 `lake build`，最后过一道独立验证门。它同时支持 OpenAI 兼容接口与 Anthropic 接口（主力用 DeepSeek 实测），可在 Linux、macOS 与 Windows PowerShell 下工作；运行时全部逻辑都在 Python 标准库内——**16 个工具、0 依赖**。

它不是套了 Lean 提示词的通用编程智能体：LeanPilot 围绕证明状态设计，能取指定位置的精确目标、不改文件试跑一行 tactic、维护带依赖关系的证明蓝图，并确保 `sorry`、自定义公理和篡改后的定理陈述都过不了验证门。

## 特性

- **全自研**：智能体主循环、模型客户端、终端界面、Lean LSP 客户端、论文解析，全部自写。
- **证明感知工具链**：目标查看、单步试跑、语义定理检索、蓝图调度、公理级验证门。
- **学术研究友好**：arXiv / Semantic Scholar 检索，从 LaTeX 源抽取定理陈述，并对接 Mathlib 候选声明。
- **费用可控**：每轮打印 token 用量；连续相同工具调用第 3 次起拦截；历史过长自动压缩。
- **顺手好用**：圆角横幅、思考动画、✓ / ✗ 结果图标、回车放行确认、Tab 补全、历史记录、`--setup` 配置向导。

## 实际效果

以下截图全部来自**真实终端会话**（pty 录制后由 [`scripts/ansi_to_svg.py`](scripts/ansi_to_svg.py) 渲染为 SVG），演示工程为一个小型 `showcase` Lean 项目，模型为 DeepSeek `deepseek-flash`。

### 1. 一次配置 —— `leanpilot --setup`

回答五个问题即可；LeanPilot 写入 `~/.leanpilot/config.json`（权限 `600`），输入密钥时屏幕不回显。

<img src="docs/screenshots/01-setup.svg" alt="leanpilot 配置向导" width="777">

### 2. 启动 —— 横幅、`/help`、`/status`

横幅显示模型、接口、掩码密钥、工作目录与工具数量；`/status` 汇报累计用量与蓝图进度。

<img src="docs/screenshots/02-startup.svg" alt="leanpilot 启动横幅、/help 与 /status" width="912">

### 3. 自然语言下任务 —— 看目标、试跑、改文件、检查

> “把 Basic.lean 中 Showcase.mul_one 的 sorry 补成完整证明：先 lean_goal 看目标，lean_step 试跑，再 edit、lean_check，最后更新蓝图并跑 lean_verify。”

智能体先看蓝图、读文件，取到目标 `⊢ n * 1 = n`，用 `lean_step` 试跑 `induction n with | zero => rfl | succ k ih => rw [Nat.succ_mul, ih]`（无剩余目标、无警告），再用 `edit` 写回文件，`lean_check` 编译通过。

<img src="docs/screenshots/03-proof-flow.svg" alt="leanpilot 证明流程：blueprint、read、lean_goal、lean_step、edit、lean_check" width="984">

### 4. 独立验证门 —— 单定理与工程级终验

`lean_verify` 查四件事：目标定理不依赖 `sorry`、无自定义 `axiom`、`#print axioms` 仅限 `propext` / `Classical.choice` / `Quot.sound`、陈述与蓝图逐字一致。单定理通过后把蓝图节点更新为 `proved`；只传蓝图调用 `lean_verify`，则按 proved 节点逐文件复核并汇总（工程级终验）。

<img src="docs/screenshots/04-verify.svg" alt="leanpilot lean_verify 单定理与工程级验收" width="984">

## 快速开始

**环境要求：** Python ≥ 3.10。Lean 4 对 Lean 工具是可选的——用 [elan](https://github.com/leanprover/elan) 安装，并确保 `lean` / `lake` 在 `PATH` 或 `~/.elan/bin` 中。

```bash
git clone https://github.com/lizhengyang-byte/leanpilot.git
cd leanpilot
pip install .
```

或免安装直接运行：

```bash
python3 -m leanpilot --version
```

配置并启动：

```bash
leanpilot --setup        # 交互配置 → ~/.leanpilot/config.json
cd /path/to/lean-project
leanpilot                # 交互模式
```

单次执行：

```bash
leanpilot -p "读 Proofs.lean，补上 Demo.mul_one 的 sorry 并验证"
```

完整参数见 `leanpilot --help`。

## 配置

优先级：命令行参数 > 环境变量 > `~/.leanpilot/config.json`。

| 环境变量 | 作用 |
|---|---|
| `LEANPILOT_PROVIDER` | `openai`（OpenAI 兼容，默认）或 `anthropic` |
| `LEANPILOT_API_KEY` | 通用密钥 |
| `LEANPILOT_BASE_URL` | 接口基础地址 |
| `LEANPILOT_MODEL` | 模型名 |
| `ANTHROPIC_API_KEY` / `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` | 按厂商自动探测 |
| `TAVILY_API_KEY` / `BRAVE_SEARCH_API_KEY` | 可选，提升搜索质量（没有则免密钥降级） |
| `LEANPILOT_MATHLIB_PATH` | 本地 `lean_search` 的额外 Mathlib 根目录 |
| `LEANPILOT_ARXIV_API_URL` / `LEANPILOT_S2_URL` / `LEANPILOT_ARXIV_EPRINT_URL` | 覆盖论文接口地址 |
| `LEANPILOT_LEANSEARCH_URL` / `LEANPILOT_LOOGLE_URL` | 覆盖定理检索地址 |
| `SEMANTIC_SCHOLAR_API_KEY` | 可选，缓解 Semantic Scholar 限流 |
| `NO_COLOR` | 关闭配色与动画 |

`~/.leanpilot/config.json` 示例（由 `--setup` 生成，权限 `600`）：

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

PowerShell 与 bash：

```powershell
$env:DEEPSEEK_API_KEY = "sk-..."
$env:LEANPILOT_MODEL   = "deepseek-chat"
```

```bash
export DEEPSEEK_API_KEY="sk-..."
```

`--setup` 内置 DeepSeek、OpenAI、Anthropic 三套预设；密钥不会打印或入库（横幅只显示如 `sk-***2e13`）。

## 使用

| 参数 | 说明 |
|---|---|
| `-p, --print TASK` | 单次执行，跑完即退出（不请求确认） |
| `-y, --yes` | 交互模式跳过逐项确认 |
| `--setup` | 交互配置向导 |
| `--model` / `--base-url` / `--api-key` / `--provider` | 临时覆盖配置 |
| `--max-steps N` | 单轮最多调用模型的次数，默认 30 |
| `--max-tokens N` | 单次回复最大 token 数 |
| `--version` | 显示版本 |

交互命令：`/clear` 清空上下文与用量，`/status` 查看模型、用量与蓝图进度，`/help` 帮助，`/exit`（或 `Ctrl-D`）退出。输入 `/` 后按 `Tab` 补全；方向键翻历史（存于 `~/.leanpilot/history`）；行尾加反斜杠 `\` 可把长任务续到下一行。变更类工具确认时：回车或 `y` 放行、`n` 拒绝、`a` 本次会话全部放行。

Windows 下 `bash` 工具自动改用 `powershell -Command`。

## 十六个内置工具

| 工具 | 作用 | 要点 |
|---|---|---|
| `read` | 读文本文件 | 带行号；`offset` / `limit` 分页；目录则列目录项 |
| `write` | 新建或整文件覆盖 | 自动建父目录 |
| `edit` | 精确字符串替换 | `old_string` 逐字一致且默认唯一；`replace_all=true` 全替换 |
| `bash` | 执行终端命令 | 合并输出 + 退出码；默认超时 120s，上限 600s；超长输出保留首尾 |
| `web_search` | 联网搜索 | 标题 / 链接 / 摘要，默认 5 条；Tavily → Brave → DuckDuckGo → 必应 依次回退 |
| `web_fetch` | 抓取网页正文 | 去脚本样式，抽正文纯文本，默认 2 万字符 |
| `lean_build` | `lake build [targets]` | 结构化错误 / 警告清单；识别未配置 `defaultTargets` 的假成功；默认超时 600s，上限 1800s |
| `lean_check` | 检查单个 Lean 文件 | `lake env lean <file>`（无工程时 `lean <file>`）；返回错误与警告清单；默认超时 120s |
| `lean_diagnostics` | 语言服务器实时诊断 | 错误 / 警告 / 信息，1 起始行列号 |
| `lean_goal` | 取证明目标 | 1 起始行列；返回 `case … ⊢ …`；无目标时明示 |
| `lean_step` | 单步试跑 tactic | `mode=insert`（默认，缩进跟随该行，`by` 后多缩进 2 格）或 `mode=replace`（替换 `sorry` / `skip`）；返回剩余目标与新增诊断，不写回原文件 |
| `lean_search` | 定理检索 | `source=auto`（默认，先本地后在线）/ `local` / `leansearch` / `loogle`；定理名、类型、模块、文档、本地位置；在线失败逐级降级并报因 |
| `paper_search` | 论文检索 | `source=auto`（默认，先 arXiv 后 Semantic Scholar）/ `arxiv` / `s2`；标题、作者、年份、链接、摘要 |
| `paper_theorems` | 论文定理清单 | arXiv id / 链接 / 本地 `.tex`；解析 theorem / lemma / definition 等环境（标题、label、行号、陈述）；`match_mathlib=true` 对前 6 条给候选 Mathlib 声明；`save_tex` 可保存合并源码；仅支持 LaTeX 源，纯 PDF 如实报错 |
| `blueprint` | 证明蓝图 | `action=init / add / update / status / next / show / graph`；节点含 `id`、`statement`、`lean_name`、`file`、`deps`、`status`（`pending` / `proved` / `failed` / `blocked`）、`notes`；默认文件 `leanpilot_blueprint.json`；`next` 只返回依赖全部 proved 的节点；拒绝环、未知依赖、重复 id |
| `lean_verify` | 独立验证门 | ① 无 `sorry`（指定 `names` 时目标定理不依赖 `sorryAx`）；② 无自定义 `axiom` 声明；③ `#print axioms` 仅限 `propext` / `Classical.choice` / `Quot.sound`；④ 陈述与蓝图逐字比对（仅折叠空白）；⑤ 只传 `blueprint` 时按 proved 节点分组逐文件验收并汇总（工程级终验）。不通过时逐项列出原因 |

**Lean 工具说明。** LSP 会话按项目根目录复用，按文件内容哈希判断是否重新同步；请求超时后关闭会话进程，下次调用重启。首次打开大工程（如依赖 Mathlib）需先等依赖编译缓存就绪，可先跑 `lean_build` 或 `lake exe cache get`。`lean_build` / `lean_check` 超时后连同子进程一并终止。

**检索说明。** 本地 `lean_search` 扫描当前目录（及 `LEANPILOT_MATHLIB_PATH` 或 `.lake/packages/mathlib/Mathlib`）的 `.lean` 声明，6 秒预算，跳过 `.lake` / `.git`。LeanSearch 用 `POST https://leansearch.net/search`；Loogle 用 `GET https://loogle.lean-lang.org/json?query=...`；服务异常时自动降级并报告原因。

**蓝图与验证说明。** 蓝图是普通 JSON，可直接查看、diff、纳入版本控制，也是断点续传的唯一进度依据。工作闭环：规划（`init` / `add`）→ 证明（`next` 取节点）→ 修复（`lean_check` / `lean_diagnostics`）→ 验收（`lean_verify` 通过后 `update status=proved`）。`lean_verify` 的临时副本（`__leanpilot_verify_<文件名>.lean`，追加 `#print axioms`）检查后自动删除，不改源文件；跟踪 `namespace` 以拼出限定名。

## 设计与架构

- **智能体循环**：请求模型 → 执行工具调用 → 回灌结果，直到得到最终答复或达到 `--max-steps`；每次请求前发出 `thinking` 事件驱动终端动画。
- **上下文保护**：单个工具结果硬截断；历史过长时自动压缩最早的过长工具输出；连续相同工具调用第 3 次起拦截。
- **接口稳健**：429 / 500 / 502 / 503 / 504 / 529 瞬态错误重试 3 次，遵守 `Retry-After`（上限 10 秒）。
- **终端界面**：真彩 / 256 色配色，`NO_COLOR`、`TERM=dumb` 退回纯文本，非 UTF-8 终端退回 ASCII 图标；readline 补全与跨会话历史。

```
leanpilot/
├── leanpilot/
│   ├── cli.py        命令行入口：交互循环、单次模式、配置向导、多行续行
│   ├── config.py     配置加载、厂商预设与自动探测
│   ├── llm.py        OpenAI 兼容 / Anthropic 客户端、消息转换、重试
│   ├── agent.py      智能体主循环、历史压缩、重复调用护栏
│   ├── prompt.py     系统提示词
│   ├── ui.py         配色、图标、横幅、动画、确认询问
│   ├── lean_lsp.py   Lean 4 语言服务器最小客户端（仅标准库）
│   └── tools/
│       ├── __init__.py    工具注册表与确认闸门
│       ├── fs.py          read / write / edit
│       ├── bash.py        bash / PowerShell
│       ├── web.py         web_search / web_fetch
│       ├── lean.py        lean_build / lean_check / lean_diagnostics / lean_goal / lean_step
│       ├── lean_search.py lean_search（本地 / LeanSearch / Loogle）
│       ├── papers.py      paper_search / paper_theorems
│       ├── blueprint.py   blueprint
│       └── verify.py      lean_verify
├── tests/            129 项测试（4 项联网用例默认跳过）
├── scripts/          ansi_to_svg.py —— 把真实 pty 录制渲染为 README 截图
├── docs/             ROADMAP.md、screenshots/、assets/
├── CHANGELOG.md
└── pyproject.toml
```

## 测试

```bash
python -m unittest discover -s tests -v
```

共 129 项：各工具单元测试、CLI 端到端测试（本地起假 OpenAI 兼容服务，子进程跑通“模型 → 工具调用 → 结果回灌 → 最终答复”，不需要真实密钥）、真实 Lean 集成测试（需 `lean` / `lake`），以及 4 项默认跳过的联网用例（设 `LEANPILOT_ONLINE_TESTS=1` 开启）。

## 路线图

- **v0.1** 内核：六工具、双接口、交互 / 单次模式、token 用量。
- **v0.2** Lean 工具层：构建、单文件检查、LSP 诊断、目标查看、单步试跑。
- **v0.3** 定理检索：本地源码 + LeanSearch + Loogle，降级报因。
- **v0.4** 论文检索：arXiv / Semantic Scholar、LaTeX 定理抽取、Mathlib 候选匹配。
- **v0.5** 长程编排：JSON 证明蓝图与依赖调度；独立验证门。
- **v0.6** 稳健性：瞬态重试、重复调用护栏、工程级终验、`/status`。
- **v0.7** 终端体验：界面重做、思考动画、回车放行、Tab 补全与历史。
- **v0.8** 人性化打磨：`--setup` 配置向导、多行续行、可操作的错误提示；英语为主的多语言主页与真实终端截图。

详见 [docs/ROADMAP.md](docs/ROADMAP.md) 与 [CHANGELOG.md](CHANGELOG.md)。

## 版本管理

语义化版本（SemVer）：`MAJOR.MINOR.PATCH`，`0.x` 阶段 MINOR 递增表示新增能力。每个版本在本地打 tag（`v0.1.0` … `v0.8.0`），变更写入 [CHANGELOG.md](CHANGELOG.md)。提交信息使用约定式前缀：`feat` / `fix` / `docs` / `test` / `chore` / `refactor`。

## 许可证

[MIT](LICENSE)

## 致谢

LeanPilot 依托 Lean 4 与 Mathlib 社区，并集成 LeanSearch、Loogle、arXiv 与 Semantic Scholar。本项目为独立工具，与上述项目无隶属关系。
