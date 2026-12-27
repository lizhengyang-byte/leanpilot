# 变更记录

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)，格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/)。

## [0.8.0] - 2026-12-28

人性化打磨与多语言主页：配置向导、多行续行与失败提示；README 以英语为主力并配套简体中文、日本語、한국어 版本，加入四张来自真实终端会话的流程截图。工具总数仍 16，零第三方依赖不变。

### 新增

- **配置向导**（`leanpilot/cli.py` 的 `run_setup`，入口 `leanpilot --setup`）
  - 内置 deepseek、openai、anthropic 三套预设，逐项询问服务商类型、接口地址、模型名与 API 密钥；直接回车取默认值
  - 终端下用 `getpass` 隐藏密钥输入；写入 `~/.leanpilot/config.json` 后置于 `600` 权限；包含 `max_steps` / `timeout` 默认值
  - 非法接口类型、空模型名或空密钥返回退出码 2 并给出原因；`Ctrl-C` / `Ctrl-D` 优雅取消
- **多行续行**：交互模式下行尾加反斜杠可续到下一行（提示符 `… `），`join_continuation` 负责拼接
- **失败提示**：模型调用失败后在错误行下方追加可操作提示（检查密钥、地址与网络；重新配置运行 `leanpilot --setup`）
- **界面细节**：`/status` 标签加粗、分隔符弱化；`/help` 补充续行与 `--setup` 技巧
- **截图工具**（`scripts/ansi_to_svg.py`）：解析 pty 录制中的 ANSI 颜色并渲染为圆角终端窗口风格 SVG；折叠思考动画帧、按显示宽度折行、按样式分段渲染；附带 4 张真实截图（`docs/screenshots/01-setup.svg`、`02-startup.svg`、`03-proof-flow.svg`、`04-verify.svg`）与标志 `docs/assets/logo.svg`
- **多语言 README**：`README.md`（English，主力）、`README.zh-CN.md`、`README.ja.md`、`README.ko.md`，顶部语言切换；徽章、流程图、工具表、架构、测试与路线图
- **测试**：新增 `tests/test_cli_polish.py` 9 项（配置向导写盘与权限、非法输入、subprocess `--setup`、失败提示、续行拼接）；总计 129 项（4 项联网默认跳过）

### 验证

- `python3 -m unittest discover -s tests`：129 项通过（skipped=4）
- 真实终端演示（`showcase` 工程，DeepSeek `deepseek-flash`，`--max-steps 12`）：模型驱动 `blueprint(status)` → `read` → `lean_goal` → `lean_step` → `edit` → `lean_check` → `lean_verify` → `blueprint(update)` → 工程级 `lean_verify` 全部通过（2/2 proved，输入 62226、输出 1520 tokens）
- pty 录制的配置向导、启动、`/help`、`/status`、证明流程与验证截图均经 `scripts/ansi_to_svg.py` 生成并通过 XML 校验

## [0.7.0] - 2026-12-27

终端体验打磨与项目收尾：界面配色与图标重做、思考进度动画、确认回车放行、Tab 补全与历史记录。工具总数仍 16，零第三方依赖不变。

### 新增

- **界面重做**（`leanpilot/ui.py`）
  - 真彩、256 色柔和配色（accent、ok、err、warn、violet），`NO_COLOR` 与 `TERM=dumb` 自动退回纯文本，非 UTF-8 终端退回 ASCII 图标
  - 圆角启动横幅：版本、模型、接口、密钥掩码、地址、目录、就绪工具数、快捷键提示；新增 `divider()` 分隔线
  - 工具结果首行按结果判定带图标：✓ 通过、✗ 失败（标红）、⎿ 普通；超长输出保留首尾并标总行数
- **流畅度**
  - `ui.Spinner`：模型思考期间显示旋转进度动画与耗时（后台线程写 stderr；非终端或 `NO_COLOR` 自动静默，停止时清行）
  - 智能体每次请求模型前发出 `thinking` 事件（`leanpilot/agent.py`），命令行据此启停动画（`leanpilot/cli.py`）
  - 交互模式接入 `readline`：历史记录存 `~/.leanpilot/history`（保留 200 条），输入 `/` 后 Tab 补全命令；无 readline 环境静默跳过
  - 变更确认提示改为 `[回车/y] 允许 · [n] 拒绝 · [a] 全部允许`，回车即放行
  - `/help` 补充操作小技巧
- **测试**：新增 `tests/test_ui.py` 10 项（工具摘要、配色开关、横幅、结果图标判定与截断、ASCII 回退、思考动画启停与静默、确认询问）；总计 120 项（4 项联网默认跳过）

### 验证

- `python3 -m unittest discover -s tests`：120 项通过（skipped=4）
- DeepSeek `deepseek-flash` 端到端（`/tmp/lp_demo_v07`，`-p` 单次模式）：read Proofs.lean 后正确汇报 add_zero、mul_one 两条定理；1 次工具调用，输入 9505、输出 85 tokens
- 项目收尾：v0.7.0 为最终打磨版本

## [0.6.0] - 2026-12-27

稳健性与工程级验收打磨：模型接口瞬态错误重试、智能体重复调用护栏、`lean_verify` 工程级验收（多文件蓝图一次终验）、交互 `/status`。工具总数仍 16，零第三方依赖不变。

### 新增

- **模型接口瞬态重试**（`leanpilot/llm.py`）
  - 状态码 `429 / 500 / 502 / 503 / 504 / 529` 自动重试，最多 3 次（`RETRY_MAX_ATTEMPTS = 3`）
  - 等待优先 `Retry-After`（截断到 `RETRY_MAX_WAIT = 10` 秒），否则 `2**(attempt-1)` 秒退避；400 等非瞬态错误、网络错误、非法 JSON 照旧直接抛出
  - 模块级 `_sleep = time.sleep` 便于测试替换
- **重复调用护栏**（`leanpilot/agent.py`）
  - 连续相同工具与参数：第 2 次照常执行并附加「勿原样重试」提示；第 3 次起（`LOOP_GUARD_LIMIT = 3`）拦截不执行并回报「重复调用拦截」；中间隔有其他工具调用则重新计数
- **`lean_verify` 工程级验收**（`leanpilot/tools/verify.py`）
  - 省略 `path` 只传 `blueprint` 时，按蓝图 `proved` 节点分组到 `file`，逐文件做 sorry、axiom、`#print axioms`、陈述比对验收并汇总：输出首行「通过|失败（文件 N 个；proved 节点 M 个；通过文件 P/N；无法验收节点 S 个）」，失败时列失败文件及详细
  - 既无 `path` 也无 `blueprint`、或蓝图无 `proved` 节点时报错拒绝；缺 `file` / `lean_name` 的 proved 节点记为无法验收并判失败
- **交互 `/status`**（`leanpilot/cli.py`）：显示模型、接口、URL、工作目录、累计用量与消息数、当前目录蓝图进度（proved/total 与 pending/failed/blocked 计数）
- **提示词同步**（`leanpilot/prompt.py`）：全部节点 proved 后以 `lean_verify(blueprint=…)` 做工程级终验

### 测试

- 新增 `tests/test_llm_retry.py` 5 项（本地 HTTP 服务：429 + 503 后成功、持续 500 三次后抛出、Anthropic 529 重试、400 不重试、`_retry_wait` 边界）
- `tests/test_agent.py` 增 2 项（重复调用拦截、非连续重复放行）；`tests/test_cli_e2e.py` 增 1 项（`/status` 显示用量与蓝图进度）；`tests/test_blueprint_verify.py` 增 1 项（工程级验收通过、失败与跳过 pending）及输入错误用例
- 总计 110 项（4 项联网用例默认跳过）

### 验证

- `python3 -m unittest discover -s tests`：110 项通过（skipped=4）
- DeepSeek `deepseek-flash` 端到端（`/tmp/lp_demo_v06`，两节点均为 proved）：模型直接调用 `lean_verify(blueprint=leanpilot_blueprint.json)`，返回「通过（文件 1 个；proved 节点 2 个；通过文件 1/1；无法验收节点 0 个）」并正确汇报结论；1 次工具调用，输入 9486、输出 140 tokens

## [0.5.0] - 2026-12-27

长程编排与独立验证：新增 `blueprint` 蓝图（节点、依赖与状态持久化，断点续传，自底向上调度）与 `lean_verify` 独立验证门（sorry、自定义 axiom、`#print axioms` 公理合规、蓝图陈述逐字比对）。工具总数 16，仍零第三方依赖。

### 新增

- **蓝图工具 `blueprint`**（`leanpilot/tools/blueprint.py`）
  - 蓝图文件默认 `leanpilot_blueprint.json`：`{version, project, nodes[]}`，节点含 `id / kind / statement / lean_name / file / deps / status / notes`
  - `action=init`（`force=true` 才允许覆盖）；`add`（id 合法性、未知依赖、自依赖、重复 id 一律拒绝）；`update`（改 `status` 为 `pending / proved / failed / blocked`，或改 `statement / lean_name / file / kind / deps / notes`）；`status`（进度计数、可执行、阻塞及待解依赖、failed / blocked 待处理项）；`next`（只返回依赖已全部 `proved` 的节点，按拓扑序，默认最多 5 个，无则列出阻塞原因或全部完成）；`show`；`graph`（Kahn 拓扑序，依赖在前，有环报错）
  - 供断点续传：蓝图是唯一进度依据，新一轮先 `status` 再从 `next` 继续；蓝图写入为系统记录，不进交互确认闸门
- **独立验证门 `lean_verify`**（`leanpilot/tools/verify.py`）
  - 纯函数：`strip_lean_comments`（去 `--` 行注释、可嵌套 `/- -/` 块注释、字符串内部，保留行号）、`find_sorry_lines`、`find_axiom_decls`、`parse_axioms_output`、`normalize_statement`（仅折叠空白）、`names_match`、`collect_declarations`（跟踪 `namespace` / `section` / `end` 补全限定名）
  - ① sorry 门：未传 `names`（整文件验收）整文件不得有 `sorry`；传 `names`（逐节点验收）目标定理不得依赖 `sorryAx`，文件内其他 `sorry` 行如实列出但不计入
  - ② 自定义 `axiom` 声明门：发现即不通过
  - ③ 公理门：源文件临时副本追加 `#print axioms`，经 `lake env lean` / `lean` 执行，依赖公理须为 `propext` / `Classical.choice` / `Quot.sound` 子集；`sorryAx` 记为目标含 sorry，其他非标准公理记违规；临时副本检查后删除
  - ④ 陈述比对：传 `blueprint` 时按 `lean_name`（全名或短名）匹配蓝图节点，与源码提取的类型签名逐字比对（仅折叠空白），不一致时并列蓝图、源码两行
  - 结论行明确「通过，可回写蓝图 status=proved」或「不通过——原因…不得标记 proved」
- **接入**：`default_tools()` 纳入 `BLUEPRINT_TOOLS`、`VERIFY_TOOLS`；系统提示词增加工作纪律第 7 条「蓝图驱动」、两工具说明与「长程任务流程（蓝图驱动，可断点续传）」五步；`ui.summarize_tool` 支持两工具；`tests/test_cli_e2e.py` 工具集合更新为 16 个
- **测试**：新增 `tests/test_blueprint_verify.py` 16 项（蓝图：解析、拓扑序、init / add / update / status / next / show / graph 全流程、断点续传、环与错误分支、不改确认闸门；验证门：注释、字符串剥离、sorry 行、axiom 声明、公理输出解析、陈述规范化、输入错误、真实 Lean 4 集成——整文件通过、部分 sorry 的目标范围、自定义 axiom 拒绝、编译错误拒绝、蓝图陈述一致与篡改不一致）；总计 101 项（默认执行 97 项，4 项联网用例需 `LEANPILOT_ONLINE_TESTS=1`）

### 验证

- `python3 -m unittest discover -s tests`：101 项通过（skipped=4）
- 真机 Lean 4.37.1 集成：整文件、单目标验收、sorry、自定义 axiom、编译错误、陈述一致与不一致各分支按预期判定
- DeepSeek `deepseek-flash` 端到端（`/tmp/lp_demo_v05`，`Proofs.lean` 两个 sorry 定理）：blueprint init → add 两节点（mul_one 依赖 add_zero）→ next 取 add_zero → edit → lean_check → lean_verify(names=Demo.add_zero, blueprint=…) 通过 → update proved → next 取 mul_one → edit → lean_verify 通过 → update proved → 整文件 lean_verify 通过（公理合规 2/2、陈述一致 2/2）；共 18 次工具调用，累计输入 94336、输出 1600 tokens
- 未做（留给后续）：多角色并行调度（当前是单智能体 + 蓝图顺序自底向上）、纯 PDF 论文解析、独立符号表

## [0.4.0] - 2026-12-27

论文检索与对齐：新增 `paper_search` 与 `paper_theorems`，可从 arXiv 论文的 LaTeX 源抽取可形式化定理清单并匹配候选 Mathlib 声明。工具总数 14，仍零第三方依赖。

### 新增

- **论文检索工具 `paper_search`**（`leanpilot/tools/papers.py`）
  - `source=arxiv`：arXiv API `GET https://export.arxiv.org/api/query`，支持自然语言（自动包成 `all:"…"` 短语）、`ti:` / `au:` / `cat:` 等字段语法与 arXiv id；解析 Atom 返回标题、作者、年份、分类、链接、摘要
  - `source=s2`：Semantic Scholar Graph API `/paper/search`；无密钥也可用，遇到 429 限流如实报告；可设 `SEMANTIC_SCHOLAR_API_KEY`
  - `source=auto`（默认）：先 arXiv，未果再降级到 Semantic Scholar
- **论文定理工具 `paper_theorems`**
  - `target` 可为 arXiv id（如 `1510.03465`）、arxiv.org 链接或本地 `.tex` 文件；arXiv 论文自动下载 e-print 源（`https://arxiv.org/e-print/<id>`），解包支持 tar（gz / bz2 / xz）、单 gzip、纯 tex，纯 PDF 论文明确报错
  - 抽取定理类环境：内置 theorem / lemma / proposition / corollary / definition / conjecture / claim / remark / example 及常见缩写，自动识别 `\newtheorem{env}{Display}` 自定义环境；返回序号、标题（含 `{\normalfont (Name) }` 写法）、label、行号、轻度清理后的陈述；跳过注释与 proof 体
  - `match_mathlib=true`：对前 6 条定理用 LeanSearch 查候选 Mathlib 声明（名称 + 类型）
  - `save_tex`：把合并后的 LaTeX 源保存到本地
  - 环境变量 `LEANPILOT_ARXIV_API_URL` / `LEANPILOT_ARXIV_EPRINT_URL` / `LEANPILOT_S2_URL` 可覆盖地址
- **接入**：`default_tools()` 纳入 `PAPER_TOOLS`；系统提示词补充论文形式化流程；`ui.summarize_tool` 支持两个新工具
- **测试**：新增 `tests/test_papers.py` 18 项（id 提取、Atom / S2 解析、e-print 解包、LaTeX 清理与定理抽取、本地 .tex 工具入口与错误分支、2 项联网用例默认跳过）；`tests/test_cli_e2e.py` 工具集合更新为 14 个；总计 85 项（默认执行 81 项，4 项联网用例需 `LEANPILOT_ONLINE_TESTS=1`）

### 验证

- 联网实测：`LEANPILOT_ONLINE_TESTS=1 python3 -m unittest tests.test_papers` 18 项全部通过（含 arXiv 检索与 `1510.03465` 定理抽取）
- 真机抽取 arXiv:1510.03465：识别 12 条定理类环境（Theorem 6、Lemma 5、Remark 1），标题、label、陈述清理正常；`match_mathlib` 返回 `Nat.primeCounting`、`Nat.infinite_setOf_prime_and_modEq`、`ArithmeticFunction.LSeries_vonMangoldt_eq`、`riemannZeta_ne_zero_of_one_le_re` 等候选（无直接对应 PNT 渐近式声明）
- DeepSeek `deepseek-flash` 端到端：`paper_search`（arXiv 5 条）→ `paper_theorems`（match_mathlib=true，前 3 条定理 + 候选）→ 总结；用量 输入 8697、输出 319 tokens

## [0.3.0] - 2026-12-27

定理检索与工具加固：新增 `lean_search`，补齐 `lean_step` 的替换模式，LSP 与子进程超时后不再残留卡死进程。

### 新增

- **定理检索工具 `lean_search`**（`leanpilot/tools/lean_search.py`）
  - `source=leansearch`：LeanSearch 新接口 `POST https://leansearch.net/search`（旧 `/api/search` 已 404），按自然语言描述返回定理名、类型、模块、文档；可用 `LEANPILOT_LEANSEARCH_URL` 覆盖地址
  - `source=loogle`：`GET https://loogle.lean-lang.org/json?query=...`，按名称或类型签名检索；服务返回空对象（索引未就绪）时明确报错、不伪造结果；可用 `LEANPILOT_LOOGLE_URL` 覆盖地址
  - `source=local`：扫描项目目录（及 `LEANPILOT_MATHLIB_PATH` 或 `.lake/packages/mathlib/Mathlib`）内 `.lean` 声明，按名称、关键词、签名片段匹配，离线可用；6 秒预算、跳过 `.lake`、`.git` 等目录
  - `source=auto`（默认）：先本地，未命中依次 LeanSearch、Loogle，逐级降级并报告失败原因
- **`lean_step` 新增 `mode` 参数**：`insert`（默认，插入到该行之后）、`replace`（用 tactic 替换该行，用于替换 `sorry`、`skip`）；插入模式下若遇到 `No goals to be solved` 附带提示改用 `replace`
- **测试**：新增 `tests/test_lean_search.py`（声明解析、匹配排序、LeanSearch / Loogle 返回解析、联网用例默认跳过）；`tests/test_lean.py` 增补 `replace` 模式与提示用例；总计 67 项（默认执行 65 项，2 项联网用例需 `LEANPILOT_ONLINE_TESTS=1`）

### 变更

- Lean LSP：请求或文件处理超时后主动关闭会话进程，下次调用自动重启，不再复用卡死会话
- `lean_build` / `lean_check`：子进程独立进程组运行，超时连同子进程（lean）一并终止，不留孤儿进程
- 系统提示词补充 `lean_search` 用法与「找定理先查 lean_search」纪律

### 验证

- LeanSearch 真机返回 3 条（`Even.add` 等），`auto` 在空工程自动降级到 LeanSearch 成功；Loogle 当前返回 `{}`，工具报告 `ValueError: Loogle 返回缺少 hits 字段` 并正常结束
- DeepSeek `deepseek-flash` 端到端：`read` → `lean_search`（auto 命中 LeanSearch）→ `lean_step`（`mode=replace` 试跑 `exact Nat.mul_comm a b`，无剩余目标、无错误）→ `edit` → `lean_check` 通过；用量 输入 22096、输出 556 tokens

## [0.2.0] - 2026-12-27

Lean 工具层：智能体可直接看见证明状态，不再只靠整文件 `lake build`。仍为零第三方依赖，仅用 Python 标准库。

### 新增

- **五个 Lean 工具**（`leanpilot/tools/lean.py`）
  - `lean_build`：封装 `lake build [targets]`，解析错误、警告（含多行消息合并）并回传结构化摘要；识别「未配置 defaultTargets 导致 Nothing to build」的假成功
  - `lean_check`：`lake env lean <file>`（无工程时 `lean <file>`），只查单文件，快于整工程构建
  - `lean_diagnostics`：经 Lean 语言服务器取单文件实时诊断（错误、警告、信息，带行列号）
  - `lean_goal`：取指定位置（1 起始行、列）的证明目标，返回 `case … ⊢ …` 文本
  - `lean_step`：把一行 tactic 临时插入指定行之后试跑（缩进跟随该行，行尾为 `by` 时多缩进 2 格），返回执行后的剩余目标与新增诊断，不写回原文件
- **Lean LSP 客户端**（`leanpilot/lean_lsp.py`）
  - 自动选择 `lake env lean --server` 或 `lean --server`，经 stdin/stdout 走 JSON-RPC
  - 处理 `textDocument/publishDiagnostics`、`$/lean/fileProgress`、`$/lean/plainGoal`；按文件内容哈希复用会话，按项目根目录缓存进程，退出时自动关闭
  - 自动在 PATH 与 `~/.elan/bin` 中查找 `lean`、`lake`
- **系统提示词**：补充 Lean 工具说明与标准流程（read → edit → lean_step → lean_check / lean_build）
- **确认闸门**：`lean_build`、`lean_check` 与 write、edit、bash 同列，交互模式需确认
- **测试**：新增 12 项 Lean 测试（解析单测 + 真实 Lean 4 集成测试，未安装 Lean 自动跳过）；总计 59 项

### 验证

- 云主机 elan 安装 Lean 4 v4.37.1，真实 Lake 工程跑通全部 5 个工具
- DeepSeek（`deepseek-flash`）端到端消 sorry：模型自行 `read` → `lean_step` 试跑 `exact Nat.add_comm a b` → `edit` → `lean_check` 通过（错误 0、警告 0），用量 输入 13368、输出 350 tokens

## [0.1.1] - 2026-12-27

### 新增

- 每轮结束后显示 token 用量（本轮与累计的输入、输出），便于控制费用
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
  - 交互模式：`/clear`、`/help`、`/exit`，`write`、`edit`、`bash` 逐项确认，`-y` 跳过
  - 单次模式：`leanpilot -p "任务"`
  - 配置：命令行参数 > 环境变量 > `~/.leanpilot/config.json`；按 `ANTHROPIC_API_KEY` / `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` 自动探测
- **测试**：43 项单元测试 + 端到端冒烟测试（本地假模型服务跑通完整工具循环）
