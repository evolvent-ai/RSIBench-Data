import os
import unittest

os.environ.setdefault("PROXY_MODEL_REF", "test-model")

from backend.e2b_eval.tool_proxy import (  # noqa: E402
    parse_qwen_tool_calls,
    recover_legacy_bash_call,
)


class ToolProxyParsingTests(unittest.TestCase):
    def test_parses_native_qwen_json_tool_call(self):
        content, calls = parse_qwen_tool_calls(
            'brief reasoning\n<tool_call>{"name":"bash","arguments":{"command":"ls"}}</tool_call>'
        )
        self.assertEqual(content, "brief reasoning")
        self.assertEqual(calls, [{"name": "bash", "arguments": {"command": "ls"}}])

    def test_recovers_one_legacy_command(self):
        calls = recover_legacy_bash_call(
            'analysis\n[command={"command": "rg -n follow_symlinks src"}]\n</assistant>'
        )
        self.assertEqual(
            calls,
            [{"name": "bash", "arguments": {"command": "rg -n follow_symlinks src"}}],
        )

    def test_rejects_ambiguous_legacy_commands(self):
        calls = recover_legacy_bash_call(
            '[command={"command":"ls"}] [command={"command":"pwd"}]'
        )
        self.assertEqual(calls, [])

    def test_deduplicates_repeated_identical_legacy_command(self):
        calls = recover_legacy_bash_call(
            '[command={"command":"ls"}] [command={"command":"ls"}]'
        )
        self.assertEqual(calls, [{"name": "bash", "arguments": {"command": "ls"}}])

    def test_recovers_repeated_identical_fenced_bash(self):
        calls = recover_legacy_bash_call(
            "analysis\n```bash\nls -la\n```\n</assistant>\n```bash\nls -la\n```"
        )
        self.assertEqual(calls, [{"name": "bash", "arguments": {"command": "ls -la"}}])

    def test_rejects_distinct_fenced_bash_commands(self):
        calls = recover_legacy_bash_call(
            "```bash\nls\n```\n```bash\npwd\n```"
        )
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
