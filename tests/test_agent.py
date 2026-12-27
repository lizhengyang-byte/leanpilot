import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from leanpilot.agent import Agent
from leanpilot.config import ConfigError, load_config, mask_key
from leanpilot.llm import to_anthropic_messages, to_openai_messages
from leanpilot.tools import ToolContext, default_tools


class ScriptedClient:
    """按脚本返回预设响应的假客户端，同时记录每次收到的参数。"""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def chat(self, system, messages, tools):
        self.calls.append({"system": system, "messages": copy.deepcopy(messages), "tools": tools})
        return self.responses.pop(0)


def make_agent(responses, tmpdir, **kw):
    events = []
    client = ScriptedClient(responses)
    agent = Agent(
        client=client,
        tools=default_tools(),
        system_prompt="sys",
        ctx=ToolContext(cwd=Path(tmpdir)),
        on_event=lambda kind, data: events.append((kind, data)),
        **kw,
    )
    return agent, client, events


class TestAgentLoop(unittest.TestCase):
    def test_tool_loop_write_then_read_then_answer(self):
        with tempfile.TemporaryDirectory() as d:
            agent, client, events = make_agent(
                [
                    {"content": "先写文件", "tool_calls": [{"id": "c1", "name": "write", "arguments": {"path": "h.txt", "content": "hi\n"}}]},
                    {"content": "", "tool_calls": [{"id": "c2", "name": "read", "arguments": {"path": "h.txt"}}]},
                    {"content": "完成", "tool_calls": []},
                ],
                d,
            )
            answer = agent.run("建个文件")
            self.assertEqual(answer, "完成")
            self.assertEqual((Path(d) / "h.txt").read_text(encoding="utf-8"), "hi\n")
            roles = [m["role"] for m in agent.messages]
            self.assertEqual(roles, ["user", "assistant", "tool", "assistant", "tool", "assistant"])
            # 第二次调用模型时，应能看到第一次工具执行的返回
            second_call_msgs = client.calls[1]["messages"]
            self.assertEqual(second_call_msgs[-1]["role"], "tool")
            self.assertIn("已新建文件", second_call_msgs[-1]["content"])
            # 第三次调用模型时，应能看到 read 的结果
            third_call_msgs = client.calls[2]["messages"]
            self.assertIn("1\thi", third_call_msgs[-1]["content"])
            # 工具定义已随请求发送
            self.assertEqual(len(client.calls[0]["tools"]), len(default_tools()))
            kinds = [e[0] for e in events]
            self.assertIn("tool_call", kinds)
            self.assertIn("tool_result", kinds)
            self.assertEqual(kinds[-1], "assistant")

    def test_unknown_tool_error_is_fed_back(self):
        with tempfile.TemporaryDirectory() as d:
            agent, client, _ = make_agent(
                [
                    {"content": "", "tool_calls": [{"id": "c1", "name": "nope", "arguments": {}}]},
                    {"content": "收尾", "tool_calls": []},
                ],
                d,
            )
            agent.run("试试")
            self.assertIn("未知工具", agent.messages[2]["content"])

    def test_invalid_json_arguments_reported(self):
        with tempfile.TemporaryDirectory() as d:
            agent, client, _ = make_agent(
                [
                    {"content": "", "tool_calls": [{"id": "c1", "name": "read", "arguments": {"_raw": "{bad json"}}]},
                    {"content": "收尾", "tool_calls": []},
                ],
                d,
            )
            agent.run("x")
            self.assertIn("不是合法 JSON", agent.messages[2]["content"])

    def test_max_steps(self):
        with tempfile.TemporaryDirectory() as d:
            responses = [
                {"content": "", "tool_calls": [{"id": f"c{i}", "name": "bash", "arguments": {"command": "echo x"}}]}
                for i in range(5)
            ]
            agent, client, _ = make_agent(responses, d, max_steps=2)
            answer = agent.run("无限循环")
            self.assertIn("最大步数上限", answer)

    def test_compaction_shrinks_old_tool_outputs(self):
        with tempfile.TemporaryDirectory() as d:
            big = "x" * 5000
            agent, client, events = make_agent(
                [
                    {"content": "", "tool_calls": [{"id": "c1", "name": "write", "arguments": {"path": "big.txt", "content": big}}]},
                    {"content": "", "tool_calls": [{"id": "c2", "name": "read", "arguments": {"path": "big.txt"}}]},
                    {"content": "完", "tool_calls": []},
                ],
                d,
                max_history_chars=3000,
            )
            agent.run("读大文件")
            tool_msgs = [m for m in agent.messages if m["role"] == "tool"]
            self.assertIn("已压缩", tool_msgs[1]["content"])
            self.assertLess(len(tool_msgs[1]["content"]), 1000)
            self.assertIn("compacted", [e[0] for e in events])

    def test_repeat_tool_call_guard(self):
        with tempfile.TemporaryDirectory() as d:
            call = {"id": "c1", "name": "bash", "arguments": {"command": "echo hit >> count.txt"}}
            agent, client, _ = make_agent(
                [
                    {"content": "", "tool_calls": [dict(call)]},
                    {"content": "", "tool_calls": [dict(call)]},
                    {"content": "", "tool_calls": [dict(call)]},
                    {"content": "收尾", "tool_calls": []},
                ],
                d,
            )
            agent.run("重复调用")
            tool_msgs = [m for m in agent.messages if m["role"] == "tool"]
            self.assertEqual(len(tool_msgs), 3)
            self.assertIn("勿原样重试", tool_msgs[1]["content"])  # 第二次仍执行但提示
            self.assertIn("重复调用拦截", tool_msgs[2]["content"])  # 第三次直接拦截
            self.assertEqual((Path(d) / "count.txt").read_text(encoding="utf-8").count("hit"), 2)

    def test_non_consecutive_repeat_is_not_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            bash = {"id": "c1", "name": "bash", "arguments": {"command": "echo hit >> count.txt"}}
            agent, client, _ = make_agent(
                [
                    {"content": "", "tool_calls": [bash]},
                    {"content": "", "tool_calls": [{"id": "c2", "name": "read", "arguments": {"path": "count.txt"}}]},
                    {"content": "", "tool_calls": [dict(bash)]},
                    {"content": "完", "tool_calls": []},
                ],
                d,
            )
            agent.run("中断后重来")
            tool_msgs = [m for m in agent.messages if m["role"] == "tool"]
            self.assertNotIn("重复调用拦截", "".join(m["content"] for m in tool_msgs))
            self.assertEqual((Path(d) / "count.txt").read_text(encoding="utf-8").count("hit"), 2)


class TestMessageConversion(unittest.TestCase):
    MSGS = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "c1", "name": "read", "arguments": {"path": "a.lean"}},
            {"id": "c2", "name": "bash", "arguments": {"command": "ls"}},
        ]},
        {"role": "tool", "tool_call_id": "c1", "name": "read", "content": "1\tx"},
        {"role": "tool", "tool_call_id": "c2", "name": "bash", "content": "exit_code: 0\nok"},
        {"role": "assistant", "content": "done"},
    ]

    def test_openai(self):
        out = to_openai_messages(self.MSGS, "sys")
        self.assertEqual(out[0], {"role": "system", "content": "sys"})
        self.assertEqual(out[1], {"role": "user", "content": "hi"})
        asst = out[2]
        self.assertEqual(len(asst["tool_calls"]), 2)
        self.assertEqual(json.loads(asst["tool_calls"][0]["function"]["arguments"]), {"path": "a.lean"})
        self.assertEqual(asst["tool_calls"][0]["function"]["name"], "read")
        self.assertEqual(out[3], {"role": "tool", "tool_call_id": "c1", "content": "1\tx"})

    def test_anthropic_merges_tool_results_into_one_user_message(self):
        out = to_anthropic_messages(self.MSGS)
        self.assertEqual([m["role"] for m in out], ["user", "assistant", "user", "assistant"])
        asst_blocks = out[1]["content"]
        self.assertEqual([b["type"] for b in asst_blocks], ["tool_use", "tool_use"])
        self.assertEqual(asst_blocks[0]["input"], {"path": "a.lean"})
        user_blocks = out[2]["content"]
        self.assertEqual([b["type"] for b in user_blocks], ["tool_result", "tool_result"])
        self.assertEqual(user_blocks[0]["tool_use_id"], "c1")
        self.assertEqual(out[3]["content"][0]["text"], "done")


class TestConfig(unittest.TestCase):
    def setUp(self):
        self.nonexistent = Path(tempfile.mkdtemp()) / "config.json"

    def load(self, env, **kw):
        with mock.patch.dict(os.environ, env, clear=True), mock.patch("leanpilot.config.CONFIG_PATH", self.nonexistent):
            return load_config(**kw)

    def test_anthropic_autodetect(self):
        cfg = self.load({"ANTHROPIC_API_KEY": "sk-ant-xxxx"})
        self.assertEqual(cfg.provider, "anthropic")
        self.assertEqual(cfg.base_url, "https://api.anthropic.com")
        self.assertTrue(cfg.model)

    def test_deepseek_autodetect(self):
        cfg = self.load({"DEEPSEEK_API_KEY": "sk-ds"})
        self.assertEqual((cfg.provider, cfg.base_url, cfg.model), ("openai", "https://api.deepseek.com/v1", "deepseek-chat"))

    def test_generic_env_and_override(self):
        cfg = self.load(
            {"LEANPILOT_API_KEY": "k", "LEANPILOT_BASE_URL": "http://localhost:8000/v1", "LEANPILOT_MODEL": "m"},
            model="override",
        )
        self.assertEqual((cfg.model, cfg.base_url, cfg.api_key), ("override", "http://localhost:8000/v1", "k"))

    def test_missing_key(self):
        with self.assertRaises(ConfigError):
            self.load({})

    def test_mask_key(self):
        self.assertEqual(mask_key("sk-1234567890abcd"), "sk-***abcd")
        self.assertEqual(mask_key("short"), "***")


if __name__ == "__main__":
    unittest.main()
