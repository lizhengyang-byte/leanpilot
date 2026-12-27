# 路线图

原则：先内核、后专精；每一步可运行、可测试、可验收。版本号按 SemVer 递增。

## v0.1 —— 内核（已完成）

- 六个工具：`read` / `write` / `edit` / `bash` / `web_search` / `web_fetch`
- OpenAI 兼容与 Anthropic 双接口；交互与 `-p` 单次两种模式
- v0.1.1：每轮显示 token 用量，便于控制费用
- 验收：47 项测试通过；端到端冒烟跑通工具循环；联网检索实测可用；DeepSeek 真机联调通过（v0.1.1）

## v0.2 —— Lean 工具层

目标：让智能体看得见证明状态，不再只靠整文件 `lake build`。

- `lean_goal`：取指定位置的证明目标
- `lean_diagnostics`：取诊断（错误 / 警告，按严重级与位置）
- `lean_build`：封装 `lake build`，只回传错误位置与首条关键信息
- `lean_step`：单步或小批量试 tactic（REPL / Pantograph）
- 验收：单文件消 sorry 闭环；20 题基准 ≥ 60% 无 sorry 通过

## v0.3 —— 定理检索

- 本地 Mathlib 索引（ripgrep）
- Loogle（按类型签名）、LeanSearch（自然语言）、Lean State Search（按当前目标找前提）
- 检索结果结构化回传，控制上下文占用
- 验收：通过率再提 10–15 个点，平均检索轮次下降

## v0.4 —— 论文检索与对齐

- arXiv / Semantic Scholar 检索与下载
- LaTeX 源解析：抽取定义、引理、定理
- 论文符号与 Mathlib 类型对照表
- 验收：给定一篇论文，能列出可形式化的主定理清单并定位所需 Mathlib 概念

## v0.5 —— 长程编排与验证

- blueprint 蓝图：Lean 骨架、证明依赖图、系统记录三合一
- 多角色：规划 → 证明 → 修复 → 验收；自底向上并行消 sorry
- 断点续传；独立验证门（`#print axioms`、陈述逐字比对）
- 验收：3 篇论文主定理或 3 个多文件工程，无 sorry、公理合规