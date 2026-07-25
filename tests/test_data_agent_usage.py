from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path


def _load_usage_module():
    path = Path(__file__).resolve().parents[1] / "runner" / "lib" / "summarize_data_agent_usage.py"
    spec = importlib.util.spec_from_file_location("summarize_data_agent_usage", path)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class DataAgentUsageTest(unittest.TestCase):
    def setUp(self) -> None:
        self.module = _load_usage_module()

    def test_claude_code_usage_uses_result_events_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp)
            write_jsonl(
                session / "agent_initial.jsonl",
                [
                    {
                        "type": "assistant",
                        "message": {
                            "id": "msg-1",
                            "usage": {
                                "input_tokens": 999,
                                "cache_creation_input_tokens": 999,
                                "cache_read_input_tokens": 999,
                                "output_tokens": 999,
                            },
                        },
                    },
                    {
                        "type": "result",
                        "total_cost_usd": 1.25,
                        "usage": {
                            "input_tokens": 10,
                            "cache_creation_input_tokens": 20,
                            "cache_read_input_tokens": 30,
                            "output_tokens": 40,
                        },
                        "modelUsage": {
                            "claude-test": {
                                "inputTokens": 10,
                                "cacheCreationInputTokens": 20,
                                "cacheReadInputTokens": 30,
                                "outputTokens": 40,
                                "costUSD": 1.25,
                                "webSearchRequests": 0,
                            }
                        },
                    },
                ],
            )

            summary = self.module.summarize_claude_code(session)

        self.assertEqual(summary["input_tokens"], 10)
        self.assertEqual(summary["cache_creation_input_tokens"], 20)
        self.assertEqual(summary["cache_read_input_tokens"], 30)
        self.assertEqual(summary["output_tokens"], 40)
        self.assertEqual(summary["total_tokens"], 100)
        self.assertEqual(summary["cost_usd"], 1.25)
        self.assertEqual(summary["source_files"], ["agent_initial.jsonl"])
        self.assertEqual(summary["by_model"]["claude-test"]["output_tokens"], 40)

    def test_datagen_script_usage_accepts_top_level_and_nested_usage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp)
            usage_log = session / "data_agent_api_usage.jsonl"
            usage_log.write_text(
                "\n".join(
                    [
                        json.dumps(
                            {
                                "source": "datagen_script",
                                "model": "claude-a",
                                "input_tokens": 1,
                                "cache_creation_input_tokens": 2,
                                "cache_read_input_tokens": 3,
                                "output_tokens": 4,
                                "cost_usd": 0.1,
                            }
                        ),
                        json.dumps(
                            {
                                "source": "datagen_script",
                                "model": "claude-a",
                                "usage": {
                                    "input_tokens": 5,
                                    "cache_creation": {
                                        "ephemeral_5m_input_tokens": 6,
                                        "ephemeral_1h_input_tokens": 7,
                                    },
                                    "cache_read_input_tokens": 8,
                                    "output_tokens": 9,
                                },
                            }
                        ),
                        "{bad json",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            summary = self.module.summarize_datagen_script_usage(usage_log, session)

        self.assertEqual(summary["input_tokens"], 6)
        self.assertEqual(summary["cache_creation_input_tokens"], 15)
        self.assertEqual(summary["cache_read_input_tokens"], 11)
        self.assertEqual(summary["output_tokens"], 13)
        self.assertEqual(summary["total_tokens"], 45)
        self.assertEqual(summary["num_calls"], 2)
        self.assertEqual(summary["invalid_lines"], 1)
        self.assertEqual(summary["cost_usd"], 0.1)
        self.assertEqual(summary["source_file"], "data_agent_api_usage.jsonl")

    def test_codex_usage_uses_turn_completed_events(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp)
            write_jsonl(
                session / "agent_initial.jsonl",
                [
                    {"type": "item.completed", "item": {"type": "agent_message", "text": "ok"}},
                    {
                        "type": "turn.completed",
                        "usage": {
                            "input_tokens": 100,
                            "cached_input_tokens": 20,
                            "output_tokens": 10,
                            "reasoning_output_tokens": 3,
                        },
                    },
                ],
            )

            summary = self.module.summarize_codex(session)

        self.assertEqual(summary["input_tokens"], 100)
        self.assertEqual(summary["cached_input_tokens"], 20)
        self.assertEqual(summary["output_tokens"], 10)
        self.assertEqual(summary["reasoning_output_tokens"], 3)
        self.assertEqual(summary["total_tokens"], 110)
        self.assertEqual(summary["num_turn_completed"], 1)
        self.assertEqual(summary["source_files"], ["agent_initial.jsonl"])

    def test_cli_writes_expected_sections_without_total_rollup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp)
            write_jsonl(
                session / "agent_initial.jsonl",
                [{"type": "result", "usage": {"input_tokens": 1, "output_tokens": 2}}],
            )
            output = session / "data_agent_usage.json"

            old_argv = sys.argv
            try:
                sys.argv = [
                    "summarize_data_agent_usage.py",
                    "--session-dir",
                    str(session),
                    "--output",
                    str(output),
                ]
                with redirect_stdout(io.StringIO()):
                    rc = self.module.main()
            finally:
                sys.argv = old_argv
            self.assertEqual(rc, 0)
            data = json.loads(output.read_text(encoding="utf-8"))

        self.assertIn("claude_code_orchestrator_usage", data)
        self.assertIn("datagen_script_api_usage", data)
        self.assertNotIn("codex_orchestrator_usage", data)
        self.assertNotIn("total_data_agent_usage", data)


def write_jsonl(path: Path, items: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(item) for item in items) + "\n", encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
