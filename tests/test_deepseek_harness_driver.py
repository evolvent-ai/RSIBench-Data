from __future__ import annotations

import argparse
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


def _load_driver_module():
    path = Path(__file__).resolve().parents[1] / "runner" / "lib" / "deepseek_harness_driver.py"
    spec = importlib.util.spec_from_file_location("deepseek_harness_driver", path)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class FakeSession:
    def __init__(self, session_id: str, final_selection: Path) -> None:
        self.session_id = session_id
        self.final_selection = final_selection
        self.prompts: list[str] = []

    def run(self, prompt: str, *, on_notification):
        self.prompts.append(prompt)
        on_notification(
            SimpleNamespace(
                method="session.event",
                payload={"sessionId": self.session_id, "event": {"type": "turn/end"}},
            )
        )
        if len(self.prompts) == 2:
            self.final_selection.write_text("{}\n", encoding="utf-8")
        return SimpleNamespace(
            session_id=self.session_id,
            finish_reason="max-tokens" if len(self.prompts) == 1 else "completed",
            final_response=f"turn {len(self.prompts)}",
        )


class FakeHarness:
    instances: list["FakeHarness"] = []
    final_selection: Path

    def __init__(self, **options) -> None:
        self.options = options
        self.start_session_calls: list[str] = []
        self.session: FakeSession | None = None
        self.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, _exc_type, _exc, _tb) -> None:
        return None

    def start_session(self, session_id: str) -> FakeSession:
        self.start_session_calls.append(session_id)
        self.session = FakeSession(session_id, self.final_selection)
        return self.session


class DeepSeekHarnessDriverTest(unittest.TestCase):
    def setUp(self) -> None:
        self.module = _load_driver_module()
        FakeHarness.instances.clear()

    def test_connection_prefers_complete_deepseek_pair(self) -> None:
        base, key = self.module.resolve_connection(
            {
                "DEEPSEEK_BASE_URL": "https://deepseek.example/v1",
                "DEEPSEEK_API_KEY": "deepseek-key",
                "OPENAI_API_KEY": "fallback-key",
            }
        )
        self.assertEqual((base, key), ("https://deepseek.example/v1", "deepseek-key"))

    def test_connection_rejects_incomplete_pairs(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "DEEPSEEK_BASE_URL and DEEPSEEK_API_KEY"):
            self.module.resolve_connection({"DEEPSEEK_API_KEY": "key"})
        with self.assertRaisesRegex(RuntimeError, "OPENAI_BASE_URL and OPENAI_API_KEY"):
            self.module.resolve_connection({"OPENAI_BASE_URL": "https://example.test/v1"})

    def test_connection_accepts_openai_compatible_fallback_pair(self) -> None:
        self.assertEqual(
            self.module.resolve_connection(
                {
                    "OPENAI_BASE_URL": "https://gateway.example/v1",
                    "OPENAI_API_KEY": "gateway-key",
                }
            ),
            ("https://gateway.example/v1", "gateway-key"),
        )

    def test_max_tokens_initial_recovers_in_same_runtime_and_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            workspace = root / "workspace"
            session_dir = root / "run"
            workspace.mkdir()
            session_dir.mkdir()
            prompt = root / "prompt.md"
            prompt.write_text("initial task\n", encoding="utf-8")
            budget_state = root / "budget.json"
            budget_state.write_text(
                json.dumps(
                    {
                        "started_at": 2_000_000_000,
                        "budget": {"wall_time_budget_sec": 10_000_000_000},
                        "remaining_tinker_cost_usd": 1.0,
                    }
                ),
                encoding="utf-8",
            )
            budget_status = workspace / "budget_status.sh"
            budget_status.write_text("echo remaining=ok\n", encoding="utf-8")
            final_selection = workspace / "final_selection.json"
            FakeHarness.final_selection = final_selection
            args = argparse.Namespace(
                workspace=workspace,
                session_dir=session_dir,
                session_root=session_dir / "deepseek_sessions",
                dsh_home=session_dir / "runner_state" / "deepseek_home",
                cordis=root / "deepseek.cordis.yml",
                session_id="data-agent",
                model="deepseek-v4-flash",
                prompt_path=prompt,
                budget_state=budget_state,
                budget_status_script=budget_status,
                final_selection=final_selection,
                wall_time_budget_sec=86400,
                min_remaining_sec=1800,
                reprompt="1",
            )

            with mock.patch.dict(
                os.environ,
                {
                    "DEEPSEEK_BASE_URL": "https://deepseek.example/v1",
                    "DEEPSEEK_API_KEY": "secret",
                },
                clear=True,
            ):
                rc = self.module.run_harness(args, FakeHarness)

            self.assertEqual(rc, 0)
            self.assertEqual(len(FakeHarness.instances), 1)
            harness = FakeHarness.instances[0]
            self.assertEqual(harness.options["max_tokens"], 384_000)
            self.assertEqual(
                harness.options["env"]["DSH_SYSTEM_PROMPT"],
                "You are a helpful software engineer assistant.",
            )
            self.assertEqual(harness.options["env"]["DSH_BASH_TIMEOUT_MS"], "86400000")
            self.assertEqual(harness.start_session_calls, ["data-agent"])
            assert harness.session is not None
            self.assertEqual(len(harness.session.prompts), 2)
            self.assertEqual(harness.session.prompts[0], "initial task\n")
            self.assertIn("remaining=ok", harness.session.prompts[1])
            self.assertIn("RSIBench-Data", harness.session.prompts[1])
            self.assertTrue((session_dir / "agent_initial.jsonl").is_file())
            self.assertTrue((session_dir / "agent_continue_1.jsonl").is_file())

    def test_cordis_matches_minimal_shape_with_long_session_compaction(self) -> None:
        path = Path(__file__).resolve().parents[1] / "runner" / "lib" / "deepseek_harness.cordis.yml"
        content = path.read_text(encoding="utf-8")
        self.assertIn("reasoningEffort: max", content)
        self.assertIn("maxTokens: 384000", content)
        self.assertIn("defaultContextWindow: 1000000", content)
        self.assertIn("id: deepseek-v4-flash\n        contextWindow: 1000000", content)
        self.assertIn("id: deepseek-v4-pro\n        contextWindow: 1000000", content)
        self.assertIn("@deepseek-ai/dsh-tool-bash-persistent", content)
        self.assertIn("@deepseek-ai/dsh-tool-str-replace-editor", content)
        self.assertIn("@deepseek-ai/dsh-token-meter", content)
        self.assertIn("@deepseek-ai/dsh-compaction-basic", content)
        self.assertIn("thresholdRatio: 0.8", content)
        self.assertIn("retainRatio: 0.16", content)
        self.assertIn("maxTokens: 8192", content)
        self.assertIn("compactionRetries: 1", content)
        self.assertIn("includeHarnessIdentity: false", content)
        self.assertIn("includeRuntimeContext: false", content)
        self.assertIn("persona: !!js process.env.DSH_SYSTEM_PROMPT ?? 'You are a helpful software engineer assistant.'", content)
        self.assertIn("compression: none", content)
        self.assertNotIn("@deepseek-ai/dsh-bash-local", content)
        self.assertNotIn("@deepseek-ai/dsh-tool-fs", content)
        self.assertNotIn("@deepseek-ai/dsh-compaction-tool-result-pruner", content)
        self.assertNotIn("@deepseek-ai/dsh-tool-subagent", content)
        self.assertNotIn("@deepseek-ai/dsh-tool-todo", content)


if __name__ == "__main__":
    unittest.main()
