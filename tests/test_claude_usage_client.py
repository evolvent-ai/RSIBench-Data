from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock


def _load_client():
    path = Path(__file__).resolve().parents[1] / "runner" / "lib" / "claude_usage_client.py"
    spec = importlib.util.spec_from_file_location("claude_usage_client", path)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class ClaudeUsageClientTest(unittest.TestCase):
    def setUp(self) -> None:
        self.module = _load_client()

    def test_append_usage_log_writes_response_usage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "usage.jsonl"
            self.module.append_usage_log(
                {
                    "id": "msg_123",
                    "model": "claude-test",
                    "stop_reason": "end_turn",
                    "usage": {
                        "input_tokens": 11,
                        "cache_creation_input_tokens": 0,
                        "cache_read_input_tokens": 7,
                        "output_tokens": 13,
                    },
                },
                source="unit_test",
                usage_log_path=log_path,
                request_model="fallback-model",
            )
            data = json.loads(log_path.read_text(encoding="utf-8"))

        self.assertEqual(data["source"], "unit_test")
        self.assertEqual(data["model"], "claude-test")
        self.assertEqual(data["response_id"], "msg_123")
        self.assertEqual(data["input_tokens"], 11)
        self.assertEqual(data["cache_read_input_tokens"], 7)
        self.assertEqual(data["output_tokens"], 13)
        self.assertEqual(data["total_tokens"], 31)

    def test_messages_url_handles_base_variants(self) -> None:
        self.assertEqual(
            self.module.anthropic_messages_url("https://example.com"),
            "https://example.com/v1/messages",
        )
        self.assertEqual(
            self.module.anthropic_messages_url("https://example.com/v1"),
            "https://example.com/v1/messages",
        )
        self.assertEqual(
            self.module.anthropic_messages_url("https://example.com/v1/messages"),
            "https://example.com/v1/messages",
        )

    def test_create_message_requires_dedicated_rollout_model(self) -> None:
        env = {
            "ANTHROPIC_MODEL": "do-not-use",
            "ANTHROPIC_API_KEY": "do-not-use",
            "ANTHROPIC_BASE_URL": "https://do-not-use.example.com",
            "DATA_AGENT_ROLL_API_KEY": "roll-key",
            "DATA_AGENT_ROLL_BASE_URL": "https://roll.example.com",
        }
        with mock.patch.object(self.module, "load_repo_env", return_value=None):
            with mock.patch.dict(os.environ, env, clear=True):
                with self.assertRaisesRegex(RuntimeError, "DATA_AGENT_ROLL_MODEL is required"):
                    self.module.create_message(messages=[{"role": "user", "content": "hi"}])

    def test_anthropic_messages_create_requires_dedicated_rollout_credentials(self) -> None:
        env = {
            "ANTHROPIC_API_KEY": "do-not-use",
            "ANTHROPIC_BASE_URL": "https://do-not-use.example.com",
        }
        with mock.patch.object(self.module, "load_repo_env", return_value=None):
            with mock.patch.dict(os.environ, env, clear=True):
                with self.assertRaisesRegex(RuntimeError, "DATA_AGENT_ROLL_API_KEY is required"):
                    self.module.anthropic_messages_create({"model": "roll", "messages": []})

            with mock.patch.dict(os.environ, {"DATA_AGENT_ROLL_API_KEY": "roll-key"}, clear=True):
                with self.assertRaisesRegex(RuntimeError, "DATA_AGENT_ROLL_BASE_URL is required"):
                    self.module.anthropic_messages_create({"model": "roll", "messages": []})


if __name__ == "__main__":
    unittest.main()
