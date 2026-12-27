import tempfile
import unittest
from pathlib import Path
from unittest import mock

from leanpilot.agent import Agent
from leanpilot.llm import AnthropicClient, OpenAIClient
from leanpilot.tools import ToolContext, default_tools


class ScriptedClient:
    def __init__(self, responses):
        self.responses = list(responses)

    def chat(self, system, messages, tools):
        return self.responses.pop(0)


class TestAgentUsage(unittest.TestCase):
    def test_usage_accumulates_across_steps(self):
        with tempfile.TemporaryDirectory() as d:
            client = ScriptedClient(
                [
                    {
                        "content": "",
                        "tool_calls": [{"id": "c1", "name": "bash", "arguments": {"command": "echo hi"}}],
                        "usage": {"input": 120, "output": 20},
                    },
                    {"content": "完成", "tool_calls": [], "usage": {"input": 180, "output": 5}},
                ]
            )
            agent = Agent(client=client, tools=default_tools(), system_prompt="s", ctx=ToolContext(cwd=Path(d)))
            agent.run("x")
            self.assertEqual(agent.usage, {"input": 300, "output": 25})

    def test_missing_usage_is_zero(self):
        with tempfile.TemporaryDirectory() as d:
            client = ScriptedClient([{"content": "done", "tool_calls": []}])
            agent = Agent(client=client, tools=default_tools(), system_prompt="s", ctx=ToolContext(cwd=Path(d)))
            agent.run("x")
            self.assertEqual(agent.usage, {"input": 0, "output": 0})


class TestClientUsage(unittest.TestCase):
    def test_openai_usage_parsed(self):
        payload = {"choices": [{"message": {"content": "ok"}}], "usage": {"prompt_tokens": 11, "completion_tokens": 7}}
        with mock.patch("leanpilot.llm._post_json", return_value=payload):
            out = OpenAIClient("https://x/v1", "k", "m").chat("s", [{"role": "user", "content": "hi"}], [])
        self.assertEqual(out["usage"], {"input": 11, "output": 7})

    def test_anthropic_usage_parsed(self):
        payload = {"content": [{"type": "text", "text": "ok"}], "usage": {"input_tokens": 9, "output_tokens": 4}}
        with mock.patch("leanpilot.llm._post_json", return_value=payload):
            out = AnthropicClient("https://x", "k", "m").chat("s", [{"role": "user", "content": "hi"}], [])
        self.assertEqual(out["usage"], {"input": 9, "output": 4})


if __name__ == "__main__":
    unittest.main()