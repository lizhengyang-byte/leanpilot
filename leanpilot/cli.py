"""命令行入口：交互式终端与 -p 单次执行两种模式。"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import __version__, ui
from .agent import Agent
from .config import ConfigError, load_config, mask_key
from .llm import LLMError, build_client
from .prompt import build_system_prompt
from .tools import ToolContext, default_tools
from .tools.bash import shell_name

HELP_TEXT = """可用命令：
  /clear   清空对话上下文与用量统计，重新开始
  /status  查看当前模型、接口、累计用量与蓝图进度
  /help    显示本帮助
  /exit    退出（或 Ctrl-D）

小技巧：输入 / 后按 Tab 补全命令；上下方向键翻阅历史；
        变更类工具确认时，回车或 y 放行、n 拒绝、a 全部放行；
        任务较长时行尾加反斜杠可续到下一行；重新配置运行 leanpilot --setup。
"""

_COMMANDS = ("/clear", "/status", "/help", "/exit")


def _setup_readline(cwd: Path):
    """历史记录（~/.leanpilot/history）与 / 命令补全；无 readline 的环境静默跳过。"""
    try:
        import readline
    except Exception:
        return None
    hist = Path.home() / ".leanpilot" / "history"
    try:
        if hist.exists():
            readline.read_history_file(str(hist))
        readline.set_history_length(200)
    except OSError:
        pass

    def complete(text: str, state: int):
        opts = [c for c in _COMMANDS if c.startswith(text)] if text.startswith("/") else []
        return opts[state] if state < len(opts) else None

    try:
        readline.set_completer(complete)
        readline.set_completer_delims(" \t\n")
        readline.parse_and_bind("tab: complete")
    except Exception:
        pass
    return hist


def _add_history(line: str) -> None:
    try:
        import readline
        readline.add_history(line)
    except Exception:
        pass


def _save_readline(hist) -> None:
    if hist is None:
        return
    try:
        import readline
        hist.parent.mkdir(parents=True, exist_ok=True)
        readline.write_history_file(str(hist))
    except Exception:
        pass


def join_continuation(first: str, reader) -> str:
    """行尾反斜杠续行：把多行拼接为一条任务（保留换行）。reader 返回下一行，None 表示输入结束。"""
    parts = [first.rstrip()]
    while parts[-1].endswith("\\"):
        parts[-1] = parts[-1][:-1].rstrip()
        nxt = reader()
        if nxt is None:
            break
        parts.append(nxt.strip())
    return "\n".join(part for part in parts if part != "").strip()


def run_setup(input_fn=input, secret_fn=None) -> int:
    """配置向导：交互式写入 ~/.leanpilot/config.json（权限 600）。"""
    import getpass
    import json

    from .config import CONFIG_PATH, PRESETS

    def ask(label: str, default: str = "") -> str:
        tip = f"（默认 {default}）" if default else ""
        try:
            ans = input_fn(f"{label}{tip}：").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n已取消。")
            raise SystemExit(0) from None
        return ans or default

    print(ui.bold("LeanPilot 配置向导"))
    print(ui.dim(f"配置文件：{CONFIG_PATH}"))
    preset = ask("服务商 preset（deepseek / openai / anthropic）", "deepseek").lower()
    kind, url, model, _env = PRESETS.get(preset, ("openai", "", "", ""))
    provider = ask("接口类型（openai / anthropic）", kind)
    if provider not in ("openai", "anthropic"):
        print(f"配置错误：接口类型只能是 openai 或 anthropic：{provider}")
        return 2
    default_url = url or ("https://api.anthropic.com" if provider == "anthropic" else "https://api.openai.com/v1")
    base_url = ask("接口地址 base_url", default_url)
    model_name = ask("模型名 model", model)
    if not model_name:
        print("配置错误：模型名不能为空。")
        return 2
    if secret_fn is None and sys.stdin.isatty():
        try:
            secret = getpass.getpass("API 密钥（输入不显示）：").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n已取消。")
            raise SystemExit(0) from None
    else:
        secret = (secret_fn or input_fn)("API 密钥：").strip()
    if not secret:
        print("配置错误：API 密钥不能为空。")
        return 2
    data = {
        "provider": provider,
        "api_key": secret,
        "base_url": base_url,
        "model": model_name,
        "max_steps": 30,
        "timeout": 300,
    }
    try:
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        try:
            os.chmod(CONFIG_PATH, 0o600)
        except OSError:
            pass
    except OSError as exc:
        print(f"配置错误：无法写入 {CONFIG_PATH}：{exc}")
        return 2
    print(ui.green("配置已保存") + f"：{CONFIG_PATH}")
    print(ui.dim("下一步：在 Lean 工程目录运行 leanpilot 直接开始；改配置时重跑 leanpilot --setup。"))
    return 0


def _llm_failure_hint() -> str:
    return ui.dim("提示：检查 API 密钥、接口地址与网络；重新配置可运行 leanpilot --setup。")


def status_text(agent: Agent, cfg, cwd: Path) -> str:
    """交互命令 /status：当前模型、接口、累计用量与蓝图进度。"""
    from .tools.blueprint import BlueprintError, counts, load_blueprint

    lines = [
        f"{ui.bold('模型')} {cfg.model} {ui.dim('·')} {ui.dim('接口')} {cfg.provider} {ui.dim('·')} {cfg.base_url or '默认'}",
        f"{ui.bold('工作目录')} {cwd}",
        f"{ui.bold('累计用量')}：输入 {agent.usage['input']} / 输出 {agent.usage['output']}；上下文消息 {len(agent.messages)} 条",
    ]
    bp = cwd / "leanpilot_blueprint.json"
    if bp.exists():
        try:
            c = counts(load_blueprint(bp))
            lines.append(
                f"蓝图 {bp.name}：进度 {c['proved']}/{c['total']}"
                f"（pending {c['pending']}，failed {c['failed']}，blocked {c['blocked']}）"
            )
        except BlueprintError as exc:
            lines.append(f"蓝图 {bp.name}：读取失败——{exc}")
    else:
        lines.append("蓝图：当前目录无 leanpilot_blueprint.json")
    return "\n".join(lines)


def _report_usage(before: dict, usage: dict) -> None:
    """每轮结束后打印 token 用量，便于控制费用。"""
    print(
        ui.dim(
            f"tokens：本轮 输入 {usage['input'] - before['input']} / 输出 {usage['output'] - before['output']}；"
            f"累计 输入 {usage['input']} / 输出 {usage['output']}"
        )
    )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="leanpilot",
        description="LeanPilot：自研终端 AI 编程智能体（面向 Lean 4 形式化证明）",
    )
    p.add_argument("prompt", nargs="*", help="任务内容；省略则进入交互模式")
    p.add_argument("-p", "--print", dest="print_prompt", metavar="TASK", help="单次执行：跑完任务即退出（非交互环境下不请求确认）")
    p.add_argument("--model", help="模型名（覆盖 LEANPILOT_MODEL 与配置文件）")
    p.add_argument("--base-url", help="接口基础地址（OpenAI 兼容服务）")
    p.add_argument("--api-key", help="API 密钥（建议改用环境变量，避免留在命令历史里）")
    p.add_argument("--provider", choices=["openai", "anthropic"], help="接口类型：openai=OpenAI 兼容（默认），anthropic=Anthropic Messages")
    p.add_argument("--max-steps", type=int, help="单轮最多调用模型的次数，默认 30")
    p.add_argument("--max-tokens", type=int, help="单次回复的最大 token 数")
    p.add_argument("-y", "--yes", action="store_true", help="交互模式下不逐项确认 write / edit / bash / lean_build / lean_check")
    p.add_argument("--setup", action="store_true", help="配置向导：交互填写服务商、模型与密钥并写入 ~/.leanpilot/config.json")
    p.add_argument("-V", "--version", action="version", version=f"leanpilot {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.setup:
        return run_setup()

    try:
        cfg = load_config(
            api_key=args.api_key,
            base_url=args.base_url,
            model=args.model,
            provider=args.provider,
            max_steps=args.max_steps,
            max_tokens=args.max_tokens,
        )
    except ConfigError as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return 2

    cwd = Path.cwd()
    client = build_client(cfg)
    tools = default_tools()

    task = args.print_prompt if args.print_prompt is not None else (" ".join(args.prompt).strip() or None)
    one_shot = args.print_prompt is not None or task is not None

    approve_all = {"flag": bool(args.yes)}

    def confirm(name: str, summary: str) -> bool:
        if approve_all["flag"]:
            return True
        choice = ui.ask_confirm(name, summary)
        if choice == "a":
            approve_all["flag"] = True
            return True
        return choice == "y"

    ctx = ToolContext(cwd=cwd, confirm=None if one_shot and not sys.stdin.isatty() else confirm)
    spinner = ui.Spinner("思考中")

    def on_event(kind: str, data: dict) -> None:
        spinner.stop()
        if kind == "thinking":
            spinner.start()
        elif kind == "assistant":
            text = (data.get("text") or "").strip()
            if text:
                print(f"\n{text}\n")
        elif kind == "tool_call":
            ui.print_tool_call(data["name"], data.get("args") or {})
        elif kind == "tool_result":
            ui.print_tool_result(data.get("result") or "")
        elif kind == "error":
            print(ui.red(f"错误：{data.get('message')}"), file=sys.stderr)
        elif kind == "compacted":
            print(ui.dim("（上下文过长，已压缩早期工具输出）"))

    agent = Agent(
        client=client,
        tools=tools,
        system_prompt=build_system_prompt(str(cwd), shell_name(), __version__),
        ctx=ctx,
        max_steps=cfg.max_steps,
        on_event=on_event,
    )

    # ---------------- 单次执行模式 ----------------
    if one_shot:
        assert task is not None
        before = dict(agent.usage)
        try:
            agent.run(task)
            _report_usage(before, agent.usage)
            return 0
        except LLMError as exc:
            print(ui.red(f"模型调用失败：{exc}"), file=sys.stderr)
            print(_llm_failure_hint(), file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            print("\n已中断。", file=sys.stderr)
            return 130
        finally:
            spinner.stop()

    # ---------------- 交互模式 ----------------
    ui.banner(
        __version__, cfg.model, str(cwd),
        provider=cfg.provider, base_url=cfg.base_url or "",
        key_masked=mask_key(cfg.api_key), tools=len(tools),
    )
    if not args.yes:
        print(ui.dim("提示：write / edit / bash / lean_build / lean_check 执行前会确认，回车即放行；加 -y 可全程跳过。") + "\n")
    hist = _setup_readline(cwd)

    try:
        while True:
            try:
                user_input = input(ui.cyan("› ")).strip()
                if user_input.endswith("\\"):
                    user_input = join_continuation(user_input, lambda: input(ui.cyan("… ")))
                else:
                    user_input = user_input.strip()
            except KeyboardInterrupt:
                print("\n（Ctrl-D 退出）")
                continue
            except EOFError:
                print("\n再见。")
                return 0

            if not user_input:
                continue
            _add_history(user_input.replace("\n", " "))
            if user_input in ("/exit", "/quit", ":q"):
                print("再见。")
                return 0
            if user_input == "/help":
                print(HELP_TEXT)
                continue
            if user_input == "/status":
                print(status_text(agent, cfg, cwd))
                continue
            if user_input == "/clear":
                agent.clear()
                agent.usage.update(input=0, output=0)
                print(ui.dim("已清空上下文与用量统计。"))
                continue

            print(ui.divider())
            before = dict(agent.usage)
            try:
                agent.run(user_input)
                _report_usage(before, agent.usage)
            except LLMError as exc:
                print(ui.red(f"模型调用失败：{exc}"), file=sys.stderr)
                print(_llm_failure_hint(), file=sys.stderr)
            except KeyboardInterrupt:
                print("\n" + ui.yellow("已中断本轮。"))
            except Exception as exc:  # noqa: BLE001 - 交互模式不因单轮异常退出
                print(ui.red(f"运行出错：{type(exc).__name__}: {exc}"), file=sys.stderr)
            finally:
                spinner.stop()
    finally:
        _save_readline(hist)
