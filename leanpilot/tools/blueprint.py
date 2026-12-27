"""证明蓝图（blueprint）：节点、依赖与状态的持久化记录（JSON）。

每个节点记录一条待证 / 已证命题：id、类型签名、Lean 声明名、所在文件、依赖与状态。
- add / update：规划与回写进度
- next：按依赖自底向上调度，返回依赖已全部 proved 的可执行节点
- status：进度总览，断点续传时先看它，再从 next 继续
- graph：拓扑顺序，依赖在前
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import Tool, ToolContext
from .fs import _resolve

DEFAULT_PATH = "leanpilot_blueprint.json"
STATUSES = ("pending", "proved", "failed", "blocked")
KINDS = ("theorem", "lemma", "definition", "instance")
ACTIONS = ("init", "add", "update", "status", "next", "show", "graph")
_ID_RE = re.compile(r"^[A-Za-z0-9_\-.]+$")


class BlueprintError(ValueError):
    """蓝图文件或节点状态错误。"""


def empty_blueprint(project: str = "") -> dict:
    return {"version": 1, "project": project, "nodes": []}


def load_blueprint(path: Path) -> dict:
    if not path.exists():
        raise BlueprintError(f"蓝图不存在：{path}（先用 action=init 创建）")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BlueprintError(f"蓝图读取失败：{path}：{exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("nodes"), list):
        raise BlueprintError(f"蓝图格式错误：{path}（缺少 nodes 列表）")
    data.setdefault("project", "")
    return data


def save_blueprint(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def split_deps(value) -> list[str]:
    """依赖输入：字符串（空格 / 逗号 / 分号分隔）或列表 → 去重保序列表。"""
    if isinstance(value, (list, tuple)):
        items = [str(v) for v in value]
    else:
        items = re.split(r"[\s,，;；]+", str(value or "").strip())
    out: list[str] = []
    for it in items:
        it = it.strip()
        if it and it not in out:
            out.append(it)
    return out


def find_node(data: dict, node_id: str) -> dict | None:
    return next((n for n in data["nodes"] if n.get("id") == node_id), None)


def topo_order(data: dict) -> list[str]:
    """依赖在前、被依赖者在后的拓扑序（Kahn）；有环抛 BlueprintError。"""
    nodes = {n["id"]: n for n in data["nodes"]}
    indeg = {nid: len(set(n.get("deps", []))) for nid, n in nodes.items()}
    dependents: dict[str, list[str]] = {nid: [] for nid in nodes}
    for nid, n in nodes.items():
        for d in set(n.get("deps", [])):
            dependents[d].append(nid)
    queue = [nid for nid in nodes if indeg[nid] == 0]
    order: list[str] = []
    while queue:
        cur = queue.pop(0)
        order.append(cur)
        for nxt in dependents[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    if len(order) != len(nodes):
        cycle = [nid for nid in nodes if nid not in order]
        raise BlueprintError(f"依赖存在环：{', '.join(cycle)}")
    return order


def validate_blueprint(data: dict) -> None:
    ids = [n.get("id") for n in data["nodes"]]
    if len(ids) != len(set(ids)):
        raise BlueprintError("蓝图节点 id 重复")
    idset = set(ids)
    for n in data["nodes"]:
        nid = n.get("id") or "?"
        if n.get("status", "pending") not in STATUSES:
            raise BlueprintError(f"节点 {nid} 状态非法：{n.get('status')}")
        for d in n.get("deps", []):
            if d == nid:
                raise BlueprintError(f"节点 {nid} 依赖自身")
            if d not in idset:
                raise BlueprintError(f"节点 {nid} 依赖不存在的节点 {d}")
    topo_order(data)  # 有环则抛错


def ready_nodes(data: dict) -> list[dict]:
    """可执行节点：pending 且依赖全部 proved，按拓扑序排列。"""
    proved = {n["id"] for n in data["nodes"] if n.get("status") == "proved"}
    nodes = {n["id"]: n for n in data["nodes"]}
    return [
        nodes[nid]
        for nid in topo_order(data)
        if nodes[nid].get("status") == "pending" and all(d in proved for d in nodes[nid].get("deps", []))
    ]


def blocked_nodes(data: dict) -> list[tuple[dict, list[str]]]:
    """被阻塞的 pending 节点，以及尚未 proved 的依赖。"""
    proved = {n["id"] for n in data["nodes"] if n.get("status") == "proved"}
    nodes = {n["id"]: n for n in data["nodes"]}
    out: list[tuple[dict, list[str]]] = []
    for nid in topo_order(data):
        n = nodes[nid]
        if n.get("status") == "pending":
            missing = [d for d in n.get("deps", []) if d not in proved]
            if missing:
                out.append((n, missing))
    return out


def counts(data: dict) -> dict[str, int]:
    c = {s: 0 for s in STATUSES}
    for n in data["nodes"]:
        st = n.get("status", "pending")
        c[st] = c.get(st, 0) + 1
    c["total"] = len(data["nodes"])
    return c


def _clip(text, limit: int = 110) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _node_line(n: dict) -> str:
    loc = n.get("file") or "—"
    if n.get("lean_name"):
        loc = f"{loc}#{n['lean_name']}"
    deps = "、".join(n.get("deps") or []) or "无"
    return f"- {n['id']}（{n.get('kind', 'theorem')}）｜{_clip(n.get('statement')) or '—'}｜{loc}｜依赖：{deps}"


def _progress(data: dict) -> str:
    c = counts(data)
    return (
        f"进度 {c['proved']}/{c['total']}（proved {c['proved']}，pending {c['pending']}，"
        f"failed {c['failed']}，blocked {c['blocked']}）"
    )


# ---------------------------------------------------------------- 工具入口


def blueprint(
    ctx: ToolContext,
    action: str,
    path: str = DEFAULT_PATH,
    id: str = "",
    statement: str = "",
    deps=None,
    lean_name: str = "",
    file: str = "",
    kind: str = "",
    notes: str = "",
    status: str = "",
    force: bool = False,
    limit: int = 5,
) -> str:
    action = str(action or "").strip().lower()
    if action not in ACTIONS:
        return f"错误：未知 action {action!r}，可用：{', '.join(ACTIONS)}"
    target = _resolve(ctx, path or DEFAULT_PATH)
    try:
        if action == "init":
            if target.exists() and not force:
                return f"错误：蓝图已存在：{target}（如需重建请传 force=true）。"
            data = empty_blueprint(str(ctx.cwd.name))
            save_blueprint(target, data)
            return (
                f"已创建蓝图 {target}（工程 {data['project']}，0 个节点）。"
                "下一步：blueprint(action=add, id=…, statement=…, lean_name=…, file=…, deps=…) 逐条加入节点。"
            )

        data = load_blueprint(target)

        if action == "add":
            nid = str(id or "").strip()
            if not nid:
                return "错误：action=add 需要 id。"
            if not _ID_RE.match(nid):
                return "错误：节点 id 只能含字母、数字、下划线、连字符、点。"
            if find_node(data, nid):
                return f"错误：节点 {nid} 已存在（改用 action=update）。"
            k = str(kind or "theorem").strip().lower() or "theorem"
            if k not in KINDS:
                return f"错误：kind 非法：{k}，可用：{', '.join(KINDS)}"
            dep_list = split_deps(deps)
            for d in dep_list:
                if d == nid:
                    return f"错误：节点 {nid} 不能依赖自身。"
                if not find_node(data, d):
                    return f"错误：依赖节点不存在：{d}（请先 add 该节点）。"
            node = {
                "id": nid,
                "kind": k,
                "statement": " ".join(str(statement or "").split()),
                "lean_name": str(lean_name or "").strip(),
                "file": str(file or "").strip(),
                "deps": dep_list,
                "status": "pending",
                "notes": str(notes or "").strip(),
            }
            data["nodes"].append(node)
            validate_blueprint(data)
            save_blueprint(target, data)
            tip = "依赖已满足，当前可执行。" if any(n["id"] == nid for n in ready_nodes(data)) else ""
            return f"已添加节点 {nid}；{_progress(data)}。{tip}"

        if action == "update":
            nid = str(id or "").strip()
            if not nid:
                return "错误：action=update 需要 id。"
            node = find_node(data, nid)
            if node is None:
                existing = ", ".join(n["id"] for n in data["nodes"]) or "无"
                return f"错误：节点不存在：{nid}（现有：{existing}）。"
            changes: list[str] = []
            if statement:
                node["statement"] = " ".join(str(statement).split())
                changes.append("statement")
            if lean_name:
                node["lean_name"] = str(lean_name).strip()
                changes.append("lean_name")
            if file:
                node["file"] = str(file).strip()
                changes.append("file")
            if kind:
                k = str(kind).strip().lower()
                if k not in KINDS:
                    return f"错误：kind 非法：{k}，可用：{', '.join(KINDS)}"
                node["kind"] = k
                changes.append("kind")
            if notes:
                node["notes"] = str(notes).strip()
                changes.append("notes")
            if deps is not None:
                dep_list = split_deps(deps)
                for d in dep_list:
                    if d == nid:
                        return f"错误：节点 {nid} 不能依赖自身。"
                    if not find_node(data, d):
                        return f"错误：依赖节点不存在：{d}。"
                node["deps"] = dep_list
                changes.append("deps")
            old_status = node.get("status", "pending")
            st = str(status or "").strip().lower()
            if st:
                if st not in STATUSES:
                    return f"错误：status 非法：{st}，可用：{', '.join(STATUSES)}"
                node["status"] = st
                changes.append(f"status {old_status} → {st}")
            if not changes:
                return "错误：没有可更新字段（可传 statement / lean_name / file / kind / deps / notes / status）。"
            validate_blueprint(data)
            save_blueprint(target, data)
            return f"节点 {nid}：已更新 {'；'.join(changes)}；{_progress(data)}。"

        if action == "status":
            c = counts(data)
            lines = [f"蓝图 {target.name}｜工程 {data.get('project') or '—'}｜{_progress(data)}"]
            ready = ready_nodes(data)
            if ready:
                lines.append(f"可执行（{len(ready)}，依赖均已 proved）：")
                lines.extend(_node_line(n) for n in ready)
            else:
                lines.append("可执行（0）")
            blocked = blocked_nodes(data)
            if blocked:
                lines.append(f"阻塞（{len(blocked)}，等依赖 proved）：")
                for n, missing in blocked:
                    lines.append(f"- {n['id']} ← 待 {'、'.join(missing)}")
            else:
                lines.append("阻塞（0）")
            attention = [n for n in data["nodes"] if n.get("status") in ("failed", "blocked")]
            if attention:
                lines.append(f"需处理（{len(attention)}）：")
                for n in attention:
                    note = _clip(n.get("notes"), 100)
                    lines.append(f"- {n['id']} [{n.get('status')}]{('：' + note) if note else ''}")
            if c["total"] and c["proved"] == c["total"]:
                lines.append("全部节点已 proved。")
            elif c["total"]:
                lines.append("继续：blueprint(action=next) 取下一批可执行节点；完工节点先 lean_verify 验收，再 update status=proved。")
            return "\n".join(lines)

        if action == "next":
            try:
                limit = max(1, min(int(limit or 5), 50))
            except (TypeError, ValueError):
                limit = 5
            c = counts(data)
            ready = ready_nodes(data)
            if ready:
                lines = [f"下一批可执行节点（可执行 {len(ready)} 个，{_progress(data)}）："]
                lines.extend(_node_line(n) for n in ready[:limit])
                if len(ready) > limit:
                    lines.append(f"…另有 {len(ready) - limit} 个可执行节点未列出。")
                lines.append("完工要求：lean_verify 通过 → blueprint(action=update, id=…, status=proved)。")
                return "\n".join(lines)
            if c["total"] and c["proved"] == c["total"]:
                return f"蓝图 next：无。{_progress(data)}，全部完成。"
            blocked = blocked_nodes(data)
            lines = [f"蓝图 next：暂无可执行节点（{_progress(data)}）。"]
            if blocked:
                lines.append("阻塞节点及其未完成依赖：")
                for n, missing in blocked:
                    lines.append(f"- {n['id']} ← 待 {'、'.join(missing)}")
            attention = [n for n in data["nodes"] if n.get("status") in ("failed", "blocked")]
            if attention:
                lines.append("需先处理（failed / blocked）：")
                for n in attention:
                    note = _clip(n.get("notes"), 100)
                    lines.append(f"- {n['id']} [{n.get('status')}]{('：' + note) if note else ''}")
            return "\n".join(lines)

        if action == "show":
            nid = str(id or "").strip()
            if not nid:
                return "错误：action=show 需要 id。"
            node = find_node(data, nid)
            if node is None:
                return f"错误：节点不存在：{nid}。"
            proved = {n["id"] for n in data["nodes"] if n.get("status") == "proved"}
            dep_bits = []
            for d in node.get("deps") or []:
                dep_bits.append(f"{d}（{'已 proved' if d in proved else '未完成'}）")
            lines = [
                f"节点 {node['id']}：",
                f"- 类型：{node.get('kind', 'theorem')}",
                f"- 陈述：{node.get('statement') or '—'}",
                f"- Lean 声明：{node.get('lean_name') or '—'} @ {node.get('file') or '—'}",
                f"- 依赖：{'、'.join(dep_bits) or '无'}",
                f"- 状态：{node.get('status', 'pending')}",
                f"- 备注：{node.get('notes') or '—'}",
            ]
            return "\n".join(lines)

        if action == "graph":
            order = topo_order(data)
            if not order:
                return f"蓝图 {target.name}：0 个节点。"
            nodes = {n["id"]: n for n in data["nodes"]}
            lines = [f"依赖图（拓扑序，依赖在前；{_progress(data)}）："]
            for i, nid in enumerate(order, 1):
                n = nodes[nid]
                deps = "、".join(n.get("deps") or [])
                lines.append(
                    f"{i}. {nid} [{n.get('status', 'pending')}]"
                    + (f" ← 依赖 {deps}" if deps else "")
                    + f"｜{_clip(n.get('statement'), 70) or '—'}"
                )
            return "\n".join(lines)

        return f"错误：未知 action {action!r}"

    except BlueprintError as exc:
        return f"错误：{exc}"


BLUEPRINT_TOOLS: list[Tool] = [
    Tool(
        name="blueprint",
        description=(
            "证明蓝图：把长程形式化任务拆成节点（定理陈述、Lean 声明名、文件、依赖），持久化到 JSON，支撑断点续传与自底向上调度。"
            "action=init 新建（force=true 可覆盖）；add 添加节点（id、statement、lean_name、file、deps、kind、notes）；"
            "update 改状态或字段（status=pending|proved|failed|blocked）；status 看总进度与可执行/阻塞节点；"
            "next 取依赖全部 proved 的下一批可执行节点；show 看单节点；graph 看拓扑顺序。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": list(ACTIONS), "description": "操作类型"},
                "path": {"type": "string", "description": "蓝图文件路径，默认 leanpilot_blueprint.json"},
                "id": {"type": "string", "description": "节点 id（add / update / show 必填）"},
                "statement": {"type": "string", "description": "定理类型签名，不含 := 与证明，如 (a b : Nat) : a * b = b * a（lean_verify 逐字比对用）"},
                "lean_name": {"type": "string", "description": "Lean 声明名（全名，如 Demo.mul_comm_demo）"},
                "file": {"type": "string", "description": "声明所在 Lean 文件（相对工程根）"},
                "deps": {"type": "string", "description": "依赖节点 id，空格或逗号分隔"},
                "kind": {"type": "string", "enum": list(KINDS), "description": "节点类型，默认 theorem"},
                "notes": {"type": "string", "description": "备注（失败原因、缺口等）"},
                "status": {"type": "string", "enum": list(STATUSES), "description": "update 时设置节点状态"},
                "force": {"type": "boolean", "description": "init 时覆盖已有蓝图，默认 false"},
                "limit": {"type": "integer", "description": "next 最多返回多少个可执行节点，默认 5"},
            },
            "required": ["action"],
        },
        handler=blueprint,
    ),
]
