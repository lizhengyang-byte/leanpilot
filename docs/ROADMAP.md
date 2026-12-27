# 路线图

原则：先内核、后专精；每一步可运行、可测试、可验收。版本号按 SemVer 递增。

## v0.1 —— 内核（已完成）

- 六个工具：`read` / `write` / `edit` / `bash` / `web_search` / `web_fetch`
- OpenAI 兼容与 Anthropic 双接口；交互与 `-p` 单次两种模式
- v0.1.1：每轮显示 token 用量，便于控制费用
- 验收：47 项测试通过；端到端冒烟跑通工具循环；联网检索实测可用；DeepSeek 真机联调通过（v0.1.1）

## v0.2 —— Lean 工具层（已完成，v0.2.0）

目标：让智能体看得见证明状态，不再只靠整文件 `lake build`。

- `lean_build`：封装 `lake build`，返回错误 / 警告结构化摘要；识别未配置 defaultTargets 的假成功
- `lean_check`：单文件检查（`lake env lean` / `lean`）
- `lean_diagnostics`：经 Lean 语言服务器取诊断
- `lean_goal`：取指定位置的证明目标（`$/lean/plainGoal`）
- `lean_step`：临时插入一行 tactic 试跑，取执行后剩余目标与新增诊断（不写回原文件）
- 验收：59 项测试通过（含真实 Lean 4 集成测试）；DeepSeek `deepseek-flash` 端到端消 sorry 闭环跑通（read → lean_step → edit → lean_check，输入 13368 / 输出 350 tokens）
- 遗留：20 题基准按用户决定不做（主线是打磨工具，不以解题数量为目标）；v0.2 验收以 59 项测试 + DeepSeek 真机消 sorry 闭环为准

## v0.3 —— 定理检索（部分完成，v0.3.0）

- 本地源码检索：`.lean` 声明解析，名称 / 关键词 / 签名片段匹配，6 秒预算（已做，`source=local`）
- LeanSearch 语义检索：新接口 `POST https://leansearch.net/search`（已做，`source=leansearch`）
- Loogle：`GET /json?query=` 客户端已做（`source=loogle`）；服务端 2026-12-27 起返回 `{}`（索引未就绪），工具自动报因降级
- 待补：Mathlib 全量本地索引常驻（当前为按需扫描）；Lean State Search（按当前目标找前提）；检索命中率度量（需 Mathlib 工程环境）

## v0.4 —— 论文检索与对齐（已完成，v0.4.0）

- arXiv / Semantic Scholar 检索：`paper_search`（arXiv 为主，S2 备选并如实报告 429 限流）
- LaTeX 源解析：`paper_theorems` 下载 arXiv e-print（tar / gzip / 单 tex），抽取 theorem / lemma / definition 等定理类环境，含标题、label、行号、清理后的陈述
- 论文符号与 Mathlib 类型对照：`match_mathlib=true` 用 LeanSearch 为定理找候选 Mathlib 声明
- 验收：85 项测试通过（4 项联网用例默认跳过）；联网实测 `1510.03465` 抽出 12 条定理并给出候选 Mathlib 声明；DeepSeek `deepseek-flash` 端到端跑通（paper_search → paper_theorems → 总结，输入 8697 / 输出 319 tokens）
- 待补：纯 PDF 论文解析（当前明确报错）；独立符号表（把论文记号逐项映射到 Mathlib 类型，当前由 LeanSearch 候选 + 智能体归纳）

## v0.5 —— 长程编排与验证（已完成，v0.5.0）

- blueprint 蓝图：`leanpilot/tools/blueprint.py`，JSON 持久化节点（id / kind / statement / lean_name / file / deps / status / notes），七个动作：`init / add / update / status / next / show / graph`；`next` 按依赖自底向上调度，只返回依赖已全部 `proved` 的节点；环、未知依赖、重复 id 拒绝
- 断点续传：蓝图文件是唯一进度依据，新一轮先 `status` 看进度，再从 `next` 继续
- 独立验证门：`lean_verify`（`leanpilot/tools/verify.py`）——sorry（整文件或目标定理范围）、自定义 `axiom` 声明、`#print axioms` 公理合规（白名单 propext / Classical.choice / Quot.sound）、与蓝图节点逐字比对陈述（仅折叠空白）
- 流程纪律：规划（init / add）→ 证明（next 取节点）→ 修复（lean_check / lean_diagnostics）→ 验收（lean_verify 通过后 update status=proved），写入系统提示词
- 验收：101 项测试通过（4 项联网默认跳过）；真机 Lean 4.37.1 各判定分支通过；DeepSeek `deepseek-flash` 端到端双节点蓝图（依赖调度 → 逐节点验收 → 整文件终验，输入 94336 / 输出 1600 tokens）；按用户决定不做基准解题，改为工具验收
- 未做（后续版本）：多角色并行调度（当前为单智能体按蓝图顺序自底向上；规划 → 证明 → 修复 → 验收以流程纪律落地，未拆独立角色进程）；验收原列的「3 篇论文主定理 / 3 个多文件工程」按用户「只做工具、不解题」决定不做

## v0.6 —— 稳健性与工程级验收（已完成，v0.6.0）

- 模型接口瞬态重试（`leanpilot/llm.py`）：HTTP 429 / 500 / 502 / 503 / 504 / 529 与网络错误自动重试，最多 3 次；有 `Retry-After` 按其等待（上限 10 秒），否则按 1 / 2 / 4 秒指数退避；400 等非瞬态错误不重试；`_sleep` 模块级可替换便于测试
- 防重复调用护栏（`leanpilot/agent.py`）：连续相同工具与参数调用第 2 次附加提示、第 3 次起拦截不执行（`LOOP_GUARD_LIMIT = 3`）；非连续重复不受限
- 工程级验收（`leanpilot/tools/verify.py`）：`lean_verify` 省略 `path` 只传 `blueprint` 时，按蓝图 `proved` 节点分组到文件逐文件验收并汇总（通过文件数 / proved 节点数 / 无法验收节点）；无 proved 节点拒绝
- 交互命令 `/status`（`leanpilot/cli.py`）：显示模型、接口、工作目录、累计用量、消息数与当前目录蓝图进度
- 验收：110 项测试通过（4 项联网默认跳过）
- 未做（后续版本）：多角色并行调度、纯 PDF 论文解析、独立符号表、Mathlib 常驻索引

## v0.7 —— 终端体验打磨与收尾（已完成，v0.7.0）

- 界面重做（`leanpilot/ui.py`）：真彩 / 256 色柔和配色（`NO_COLOR` 与 `TERM=dumb` 自动退回纯文本，非 UTF-8 终端退回 ASCII 图标）；圆角启动横幅（模型、接口、密钥掩码、地址、目录、工具数）；工具结果首行带 ✓ / ✗ / ⎿ 图标，失败标红；超长输出保留首尾并标总行数
- 流畅度：模型思考时终端显示旋转进度动画（后台线程写 stderr，非终端静默）；交互模式接入 `readline` 历史记录（`~/.leanpilot/history`，保留 200 条）与 `/` 命令 Tab 补全；变更确认回车即放行；智能体每次请求模型前发 `thinking` 事件供界面切换动画
- 验收：120 项测试通过（4 项联网默认跳过）
- 项目收尾：v0.7.0 为打磨收尾版本；未做项（多角色并行调度、纯 PDF 论文解析、独立符号表、Mathlib 常驻索引）留作后续方向

## v0.8 —— 人性化打磨与多语言主页（已完成，v0.8.0）

- 配置向导：`leanpilot --setup`（deepseek / openai / anthropic 预设、getpass 隐藏密钥、写 `~/.leanpilot/config.json` 权限 600）
- 交互续行：行尾 `\` 续到下一行（`join_continuation`）；`/status` 标签排版优化；`/help` 补充技巧
- 失败提示：模型调用失败后给出可操作提示（检查密钥 / 地址 / 网络；重跑 `leanpilot --setup`）
- 主页：英语为主力的 `README.md`，配 `README.zh-CN.md` / `README.ja.md` / `README.ko.md`；徽章、标志、四张真实终端截图（配置向导 → 启动 /help /status → 自然语言证明流程 → 单定理与工程级终验）；`scripts/ansi_to_svg.py` 把 pty 录制渲染为 SVG
- 验收：129 项测试通过（4 项联网默认跳过）；`showcase` 工程 + DeepSeek `deepseek-flash` 真机全流程 12 步通过（2/2 proved，输入 62226 / 输出 1520 tokens）
- 收尾：v0.8.0 为最终交付版本
