# LeanPilot

**自研终端 AI 编程智能体，面向 Lean 4 形式化证明。**

从零编写，不基于任何现有 Coding Agent 框架或扩展包；运行时零第三方依赖（只用 Python 标准库）。

当前版本 **v0.7.0**（打磨收尾版）：内核六个工具（文件读写改、终端执行、联网检索），Lean 工具层六个工具（构检、诊断、目标、单步试跑、定理检索），论文工具两个（论文检索、LaTeX 源定理清单与 Mathlib 候选匹配），长程编排两个（蓝图、独立验证门）。共十六个工具。

## 特性

- **六个内置工具**：`read` / `write` / `edit` / `bash` / `web_search` / `web_fetch`
- **Lean 工具层（六个）**：`lean_build` / `lean_check` / `lean_diagnostics` / `lean_goal` / `lean_step` / `lean_search`。前五个经 `lake` / `lean` 命令与 Lean 自带语言服务器（`lean --server`）工作，需本机已安装 Lean 4 工具链（推荐 elan，`lean` / `lake` 在 PATH 或 `~/.elan/bin`）；`lean_search` 走本地源码 + LeanSearch + Loogle，无需 Lean 环境
- **论文工具（两个）**：`paper_search` / `paper_theorems`。检索走 arXiv（主）与 Semantic Scholar（备选）；定理抽取下载 arXiv LaTeX e-print 源（tar / gzip / 单 tex），解析 theorem / lemma / definition 等环境，可选 `match_mathlib=true` 用 LeanSearch 匹配候选 Mathlib 声明
- **长程编排（两个）**：`blueprint` 蓝图（节点、依赖、状态持久化到 JSON；`next` 按依赖自底向上调度；`status` 看进度、断点续传）；`lean_verify` 独立验证门（整文件 / 目标定理 sorry、自定义 axiom、`#print axioms` 公理合规、与蓝图陈述逐字比对；只传 `blueprint` 时按蓝图 proved 节点逐文件做工程级验收并汇总）
- **双接口**：OpenAI 兼容（`/chat/completions`，适用 DeepSeek、通义、Kimi、GLM、vLLM 等）与 Anthropic（`/v1/messages`）
- **跨平台终端**：Linux / macOS 用 `bash`，Windows PowerShell 下自动改用 `powershell -Command`
- **安全确认**：交互模式下 `write` / `edit` / `bash` / `lean_build` / `lean_check` 逐项询问；`-y` 跳过
- **用量可见**：每轮结束显示本轮与累计 token 用量，便于控制费用
- **上下文保护**：单个工具结果硬截断；历史过长时自动压缩最早的过长工具输出；连续相同工具调用第 3 次起拦截（防刷 token）
- **接口稳健**：模型接口遇 429 / 5xx 瞬态错误自动重试（最多 3 次，优先 Retry-After，上限 10 秒）
- **终端体验**：圆角启动横幅；工具结果首行带 ✓ / ✗ / ⎿ 图标并自动标红报错；模型思考时显示进度动画（非终端自动静默）；确认询问回车即放行；交互模式支持 Tab 补全 `/` 命令、上下键历史记录（`~/.leanpilot/history`），可用 `NO_COLOR=1` 关闭配色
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
  ╭─ ● LeanPilot v0.7.0  ·  自研终端 AI 编程智能体  ·  Lean 4 形式化证明
  │  模型 deepseek-chat  ·  接口 openai
  │  密钥 sk-***abcd  ·  地址 https://api.deepseek.com/v1
  │  目录 D:\lean-demo
  ╰─ 16 个工具就绪  ·  /help 帮助 · /status 状态 · /clear 清空 · Ctrl-D 退出

提示：write / edit / bash / lean_build / lean_check 执行前会确认，回车即放行；加 -y 可全程跳过。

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

交互模式内置命令：`/clear` 清空上下文与用量统计，`/status` 查看模型、用量与当前蓝图进度，`/help` 帮助，`/exit` 退出（或 `Ctrl-D`）。输入 `/` 后按 Tab 补全命令，上下方向键翻阅历史；确认询问时回车或 `y` 放行、`n` 拒绝、`a` 全部放行；模型思考时终端显示进度动画。

## 内置工具

| 工具 | 作用 | 要点 |
|---|---|---|
| `read` | 读文本文件 | 带行号；`offset` / `limit` 分页；目录则列目录项 |
| `write` | 新建或整文件覆盖 | 自动建父目录 |
| `edit` | 精确字符串替换 | `old_string` 须逐字一致且默认唯一；`replace_all=true` 全替换 |
| `bash` | 执行终端命令 | 合并输出 + 退出码；默认超时 120s，上限 600s；超长输出保留首尾 |
| `web_search` | 联网搜索 | 返回标题 / 链接 / 摘要，默认 5 条 |
| `web_fetch` | 抓取网页正文 | 去脚本样式，抽正文纯文本，默认 2 万字符 |
| `lean_build` | `lake build [targets]` | 返回成功/失败、错误与警告清单（多行消息合并）；识别未配置 defaultTargets 的假成功；默认超时 600s，上限 1800s |
| `lean_check` | 检查单个 Lean 文件 | `lake env lean <file>`（无工程时 `lean <file>`）；返回错误与警告清单；默认超时 120s |
| `lean_diagnostics` | 语言服务器实时诊断 | 返回错误 / 警告 / 信息，带 1 起始行列号 |
| `lean_goal` | 取证明目标 | 位置为 1 起始的行、列；返回 `case … ⊢ …` 目标文本；无目标时明示 |
| `lean_step` | 单步试跑 tactic | `mode=insert`（默认）把一行 tactic 临时插入指定行之后（缩进跟随该行，行尾为 `by` 多缩进 2 格）；`mode=replace` 用 tactic 替换该行（替换 `sorry` / `skip`）；返回执行后剩余目标与新增诊断，不写回原文件 |
| `lean_search` | 定理检索 | `source=auto`（默认，先本地后在线）/ `local` / `leansearch` / `loogle`；返回定理名、类型、模块、文档、本地位置；在线失败逐级降级并报告原因 |
| `paper_search` | 论文检索 | `source=auto`（默认，先 arXiv 后 Semantic Scholar）/ `arxiv` / `s2`；返回标题、作者、年份、链接、摘要；可选 `SEMANTIC_SCHOLAR_API_KEY`；地址可用 `LEANPILOT_ARXIV_API_URL` / `LEANPILOT_S2_URL` 覆盖 |
| `paper_theorems` | 论文定理清单 | `target` 为 arXiv id / arxiv.org 链接 / 本地 `.tex`；自动下载 LaTeX e-print 源，抽取定理类环境（标题、label、行号、陈述）；`match_mathlib=true` 对前 6 条用 LeanSearch 给候选 Mathlib 声明；`save_tex` 可保存合并源码；仅支持有 LaTeX 源的论文，纯 PDF 如实报错 |
| `blueprint` | 证明蓝图 | `action=init / add / update / status / next / show / graph`；节点记录 `id`、`statement`（类型签名，不含 `:=`）、`lean_name`、`file`、`deps`、`status`（`pending` / `proved` / `failed` / `blocked`）、`notes`；默认文件 `leanpilot_blueprint.json`；`next` 只返回依赖已全部 `proved` 的节点；含环 / 未知依赖 / 重复 id 直接拒绝 |
| `lean_verify` | 独立验证门 | ① 未传 `names` 时整文件不得有 `sorry`，传 `names` 时目标定理不得依赖 `sorryAx`；② 文件内不得有自定义 `axiom` 声明；③ 对每个目标定理跑 `#print axioms`，依赖公理限于 `propext` / `Classical.choice` / `Quot.sound`；④ 传 `blueprint` 时按 `lean_name` 与蓝图节点逐字比对陈述（仅折叠空白）；⑤ 省略 `path` 只传 `blueprint` 时，按蓝图 `proved` 节点分组到文件逐文件验收并汇总（工程级终验）。不通过时逐项列出原因 |

Lean 工具说明：LSP 会话按项目根目录复用，按文件内容哈希判断是否重新同步；请求或文件处理超时后自动关闭会话进程，下次调用重启。首次打开大工程（如依赖 Mathlib）需等依赖编译缓存就绪，否则会提示超时并建议先 `lean_build` 或 `lake exe cache get`。`lean_build` / `lean_check` 超时后连同子进程一并终止。

`lean_search` 说明：本地检索扫描当前目录（及 `LEANPILOT_MATHLIB_PATH` 或 `.lake/packages/mathlib/Mathlib`）的 `.lean` 声明，6 秒预算，跳过 `.lake` / `.git` 等目录；LeanSearch 用 `POST https://leansearch.net/search`，Loogle 用 `GET https://loogle.lean-lang.org/json?query=...`；地址可用 `LEANPILOT_LEANSEARCH_URL` / `LEANPILOT_LOOGLE_URL` 覆盖。

`paper_theorems` 说明：e-print 下载地址 `https://arxiv.org/e-print/<id>`（`LEANPILOT_ARXIV_EPRINT_URL` 可覆盖）；解包支持 tar（gz / bz2 / xz）、单 gzip、纯 tex；只提供 PDF 的论文报错。定理陈述经轻度清理（去 `\label` / `\cite` / 字体命令，保留数学记号），开头 `{\normalfont (Name) }` 形式的定理名会被识别为标题。

`blueprint` / `lean_verify` 说明：蓝图是普通 JSON 文件，可直接查看、纳入版本控制，也是断点续传的唯一进度依据；智能体按「规划（init / add）→ 证明（next 取节点）→ 修复（lean_check / lean_diagnostics）→ 验收（lean_verify 通过后 update status=proved）」流程工作，系统提示词已写入该纪律。`lean_verify` 的临时副本（`__leanpilot_verify_<文件名>.lean`，追加 `#print axioms` 行）在检查后自动删除，不改动源文件；`#print axioms` 需要 Lean 工具链，源码里的 `namespace` 会被跟踪以拼出限定名。停用公理只在白名单（`propext` / `Classical.choice` / `Quot.sound`）内放行。

## 项目结构

```
leanpilot/
├── leanpilot/
│   ├── cli.py        命令行入口（交互 / 单次）
│   ├── config.py     配置加载与厂商探测
│   ├── llm.py        OpenAI 兼容 / Anthropic 客户端、消息格式转换
│   ├── agent.py      智能体主循环、历史压缩
│   ├── prompt.py     系统提示词
│   ├── ui.py         终端界面：配色、图标、横幅、思考动画、确认询问
│   ├── lean_lsp.py   Lean 4 语言服务器最小客户端（仅标准库）
│   └── tools/
│       ├── __init__.py   工具注册表、确认闸门
│       ├── fs.py         read / write / edit
│       ├── bash.py       bash / PowerShell
│       ├── web.py        web_search / web_fetch
│       ├── lean.py       lean_build / lean_check / lean_diagnostics / lean_goal / lean_step
│       ├── lean_search.py  lean_search（本地 / LeanSearch / Loogle）
│       ├── papers.py     paper_search / paper_theorems（arXiv / S2 / LaTeX 解析）
│       ├── blueprint.py  blueprint（蓝图：节点 / 依赖 / 状态持久化、断点续传、自底向上调度）
│       └── verify.py     lean_verify（独立验证门：sorry / axiom / #print axioms / 陈述逐字比对）
├── tests/            120 项测试（Lean 集成测试需本机 Lean，4 项联网用例默认跳过）
├── docs/ROADMAP.md   版本路线图
└── CHANGELOG.md      变更记录
```

## 测试

```bash
python -m unittest discover -s tests -v
```

端到端用例会本地起一个假的 OpenAI 兼容服务，子进程跑通「模型 → 工具调用 → 结果回灌 → 最终答复」全链路，不需要真实密钥。

## 路线图

- **v0.1** 内核：六工具 + 双接口 + 交互/单次两种模式 + token 用量显示
- **v0.2** Lean 工具层：`lean_build`、`lean_check`、`lean_diagnostics`、`lean_goal`、`lean_step`
- **v0.3** 定理检索：`lean_search`（本地源码 + LeanSearch + Loogle）；待补 Mathlib 常驻索引、Lean State Search
- **v0.4** 论文检索与对齐：`paper_search`（arXiv / Semantic Scholar）、`paper_theorems`（LaTeX 源定理清单、候选 Mathlib 声明匹配）
- **v0.5** 长程编排与验证：`blueprint` 蓝图（节点 / 依赖 / 状态持久化、自底向上调度、断点续传）、`lean_verify` 独立验证门（sorry、自定义 axiom、`#print axioms`、陈述逐字比对）
- **v0.6** 稳健性与工程级验收：模型接口瞬态重试、重复调用护栏、`lean_verify` 工程级验收（多文件蓝图一次终验）、交互 `/status`
- **v0.7（当前 · 收尾）** 终端体验打磨：圆角横幅、结果图标与错误标红、思考动画、确认询问回车放行、Tab 补全与历史记录、柔和配色；项目至此收尾

详见 [docs/ROADMAP.md](docs/ROADMAP.md)。

## 版本管理

- 语义化版本（SemVer）：`MAJOR.MINOR.PATCH`，当前 `0.x` 阶段 MINOR 递增表示新增能力。
- 每个版本打 git tag（`v0.1.0` 起），变更写入 [CHANGELOG.md](CHANGELOG.md)。
- 提交信息用约定式前缀：`feat` / `fix` / `docs` / `test` / `chore` / `refactor`。

## 许可证

[MIT](LICENSE)
