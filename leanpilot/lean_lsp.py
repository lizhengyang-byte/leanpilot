"""Lean 4 语言服务器（LSP）最小客户端，仅用标准库。

原理：以 `lake env lean --server`（无 lakefile 时退回 `lean --server`）启动 Lean 自带的 LSP 服务，
经 stdin/stdout 走 JSON-RPC：
- `textDocument/publishDiagnostics` 通知 → 取诊断（错误 / 警告，位置按 0 起始返回）
- `$/lean/plainGoal` 请求 → 取指定位置的证明目标（Lean 4 扩展方法）

进程级缓存：按项目根目录复用同一个 LeanLSP 会话；进程退出时自动关闭。
"""

from __future__ import annotations

import atexit
import hashlib
import json
import os
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path

DEFAULT_TIMEOUT = 120.0  # 单次请求 / 等待文件处理的默认超时（秒）

SEVERITY_NAMES = {1: "error", 2: "warning", 3: "info", 4: "hint"}


class LeanUnavailable(RuntimeError):
    """找不到 lean / lake 可执行文件，或无法启动语言服务器。"""


class LeanLSPError(RuntimeError):
    """LSP 请求超时、服务异常或连接断开。"""


def find_lean_tool(name: str) -> str | None:
    """在 PATH 与 elan 默认安装目录中查找 lean / lake。"""
    found = shutil.which(name)
    if found:
        return found
    suffixes = (".exe", ".cmd", ".bat", "") if os.name == "nt" else ("",)
    elan_bin = Path.home() / ".elan" / "bin"
    for suffix in suffixes:
        cand = elan_bin / f"{name}{suffix}"
        if cand.exists():
            return str(cand)
    return None


def has_lakefile(root: Path) -> bool:
    return any((root / n).exists() for n in ("lakefile.lean", "lakefile.toml", "lakefile"))


def lsp_command(root: Path) -> list[str]:
    if has_lakefile(root):
        lake = find_lean_tool("lake")
        if lake:
            return [lake, "env", "lean", "--server"]
    lean = find_lean_tool("lean")
    if lean:
        return [lean, "--server"]
    raise LeanUnavailable(
        "未找到 lean 可执行文件。请先安装 elan（https://lean-lang.org/use/），"
        "并确保 lean / lake 在 PATH 中（默认安装于 ~/.elan/bin）。"
    )


class LeanLSP:
    """单个项目根目录对应的 Lean LSP 会话。"""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.proc: subprocess.Popen | None = None
        self._q: queue.Queue = queue.Queue()
        self._responses: dict[int, dict] = {}
        self._diagnostics: dict[str, list] = {}
        self._diag_version: dict[str, int] = {}
        self._progress: dict[str, bool] = {}
        self._versions: dict[str, int] = {}
        self._hashes: dict[str, str] = {}
        self._next_id = 0
        self._lock = threading.RLock()

    # ------------------------------------------------------------ 进程管理

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self, timeout: float = 60.0) -> None:
        with self._lock:
            if self.alive():
                return
            cmd = lsp_command(self.root)
            try:
                self.proc = subprocess.Popen(
                    cmd,
                    cwd=str(self.root),
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                )
            except OSError as exc:
                raise LeanUnavailable(f"无法启动 Lean 语言服务器：{exc}") from None
            self._q = queue.Queue()
            self._responses.clear()
            self._versions.clear()
            self._hashes.clear()
            self._diagnostics.clear()
            self._progress.clear()
            threading.Thread(target=self._reader, args=(self.proc, self._q), daemon=True).start()
            self._request(
                "initialize",
                {"processId": os.getpid(), "rootUri": self.root.as_uri(), "capabilities": {}},
                timeout=timeout,
            )
            self._notify("initialized", {})

    def close(self) -> None:
        with self._lock:
            proc = self.proc
            if proc is None:
                return
            self.proc = None
            try:
                if proc.poll() is None:
                    self._write({"jsonrpc": "2.0", "id": 0, "method": "shutdown", "params": None}, proc)
                    self._write({"jsonrpc": "2.0", "method": "exit", "params": None}, proc)
                    try:
                        proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        proc.kill()
            except Exception:  # noqa: BLE001 - 关闭阶段不再抛错
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
            for stream in (proc.stdin, proc.stdout):
                try:
                    if stream is not None:
                        stream.close()
                except Exception:  # noqa: BLE001
                    pass

    # ------------------------------------------------------------ 收发底层

    @staticmethod
    def _reader(proc: subprocess.Popen, q: queue.Queue) -> None:
        stream = proc.stdout
        if stream is None:
            return
        while True:
            headers: dict[str, str] = {}
            while True:
                line = stream.readline()
                if not line:
                    return
                line = line.decode("utf-8", "replace").strip()
                if not line:
                    break
                if ":" in line:
                    k, v = line.split(":", 1)
                    headers[k.strip().lower()] = v.strip()
            try:
                length = int(headers.get("content-length", "0"))
            except ValueError:
                length = 0
            if length <= 0:
                continue
            body = stream.read(length)
            if not body:
                return
            try:
                q.put(json.loads(body.decode("utf-8", "replace")))
            except json.JSONDecodeError:
                continue

    @staticmethod
    def _write(msg: dict, proc: subprocess.Popen) -> None:
        data = json.dumps(msg, ensure_ascii=False).encode("utf-8")
        stdin = proc.stdin
        if stdin is None:
            raise LeanLSPError("Lean 语言服务器的 stdin 不可用。")
        stdin.write(b"Content-Length: %d\r\n\r\n" % len(data) + data)
        stdin.flush()

    def _send(self, msg: dict) -> None:
        if not self.alive():
            raise LeanLSPError("Lean 语言服务器已退出（可检查项目是否可正常 lake build）。")
        try:
            self._write(msg, self.proc)  # type: ignore[arg-type]
        except (BrokenPipeError, OSError, ValueError):
            raise LeanLSPError("与 Lean 语言服务器的连接已断开。") from None

    def _notify(self, method: str, params: dict) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def _handle(self, msg: dict) -> None:
        if "method" in msg:
            method = msg["method"]
            if "id" in msg:  # 服务端反向请求：给最小应答，避免服务端挂起
                result = [None] * len((msg.get("params") or {}).get("items") or []) if method == "workspace/configuration" else None
                try:
                    self._send({"jsonrpc": "2.0", "id": msg["id"], "result": result})
                except LeanLSPError:
                    pass
                return
            params = msg.get("params") or {}
            if method == "textDocument/publishDiagnostics":
                uri = params.get("uri") or ""
                self._diagnostics[uri] = params.get("diagnostics") or []
                if params.get("version") is not None:
                    self._diag_version[uri] = params.get("version")
            elif method == "$/lean/fileProgress":
                uri = params.get("uri") or (params.get("textDocument") or {}).get("uri") or ""
                self._progress[uri] = bool(params.get("processing"))
        elif "id" in msg:
            self._responses[msg["id"]] = msg

    def _pump(self, timeout: float) -> None:
        """取一条消息并处理；超时返回。"""
        try:
            msg = self._q.get(timeout=max(0.01, timeout))
        except queue.Empty:
            if not self.alive():
                self.close()
                raise LeanLSPError("Lean 语言服务器已退出。")
            return
        self._handle(msg)

    def _drain(self) -> None:
        while True:
            try:
                msg = self._q.get_nowait()
            except queue.Empty:
                return
            self._handle(msg)

    def _request(self, method: str, params: dict, timeout: float = DEFAULT_TIMEOUT):
        self._next_id += 1
        rid = self._next_id
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        deadline = time.monotonic() + timeout
        while rid not in self._responses:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self.close()  # 超时视为会话卡死，关闭后下次调用重启
                raise LeanLSPError(f"Lean 语言服务器在 {timeout:.0f}s 内未响应 {method}。")
            self._pump(min(0.5, remaining))
        resp = self._responses.pop(rid)
        if "error" in resp:
            err = resp["error"]
            raise LeanLSPError(f"LSP 错误：{err.get('message') if isinstance(err, dict) else err}")
        return resp.get("result")

    # ------------------------------------------------------------ 文档同步

    def _sync(self, path: Path) -> tuple[str, bool]:
        """把磁盘文件内容同步给语言服务器。返回 (uri, 是否有变化)。"""
        path = path.resolve()
        uri = path.as_uri()
        text = path.read_text(encoding="utf-8", errors="replace")
        digest = hashlib.md5(text.encode("utf-8", "replace")).hexdigest()
        if self._hashes.get(uri) == digest:
            return uri, False
        self._drain()
        self._hashes[uri] = digest
        self._diagnostics.pop(uri, None)
        self._progress[uri] = True
        if uri in self._versions:
            self._versions[uri] += 1
            self._notify(
                "textDocument/didChange",
                {
                    "textDocument": {"uri": uri, "version": self._versions[uri]},
                    "contentChanges": [{"text": text}],
                },
            )
        else:
            self._versions[uri] = 1
            self._notify(
                "textDocument/didOpen",
                {"textDocument": {"uri": uri, "languageId": "lean4", "version": 1, "text": text}},
            )
        return uri, True

    def _wait_ready(self, uri: str, timeout: float) -> None:
        """等待 Lean 完成对该文件的处理（fileProgress 结束且诊断已发布）。"""
        deadline = time.monotonic() + timeout
        while True:
            done = not self._progress.get(uri, True)
            have = uri in self._diagnostics and self._diag_version.get(uri) == self._versions.get(uri)
            # 个别版本 publishDiagnostics 不带 version：退化为“有诊断即算”
            if done and (have or (uri in self._diagnostics and self._diag_version.get(uri) is None)):
                return
            if time.monotonic() >= deadline:
                self.close()  # 释放卡在导入 / 编译中的进程，下次调用重启
                raise LeanLSPError(
                    f"Lean 在 {timeout:.0f}s 内未完成文件处理。可能原因：依赖未构建（先运行 lean_build 或 lake exe cache get），或文件过大。"
                )
            self._pump(min(0.4, max(0.01, deadline - time.monotonic())))

    # ------------------------------------------------------------ 对外接口

    def diagnostics(self, path: Path, timeout: float = DEFAULT_TIMEOUT) -> list[dict]:
        with self._lock:
            self.start()
            uri, changed = self._sync(path)
            if changed:
                self._wait_ready(uri, timeout)
            return list(self._diagnostics.get(uri, []))

    def goal(self, path: Path, line: int, column: int = 1, timeout: float = DEFAULT_TIMEOUT) -> dict | None:
        """line / column 均为 1 起始。返回 Lean 的 plainGoal 结果（None 表示该处无目标）。"""
        with self._lock:
            self.start()
            uri, changed = self._sync(path)
            if changed:
                self._wait_ready(uri, timeout)
            return self._request(
                "$/lean/plainGoal",
                {"textDocument": {"uri": uri}, "position": {"line": max(0, line - 1), "character": max(0, column - 1)}},
                timeout=timeout,
            )


# ------------------------------------------------------------ 会话缓存

_SESSIONS: dict[str, LeanLSP] = {}
_SESSIONS_LOCK = threading.Lock()


def get_session(root: Path) -> LeanLSP:
    key = str(Path(root).resolve())
    with _SESSIONS_LOCK:
        session = _SESSIONS.get(key)
        if session is None or not session.alive():
            if session is not None:
                session.close()
            session = LeanLSP(Path(key))
            _SESSIONS[key] = session
        return session


def close_sessions() -> None:
    with _SESSIONS_LOCK:
        for session in _SESSIONS.values():
            session.close()
        _SESSIONS.clear()


atexit.register(close_sessions)
