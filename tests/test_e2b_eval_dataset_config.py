from __future__ import annotations

import tempfile
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.e2b_eval.e2b_eval import (
    RETRYABLE_INFRA_EXCEPTION_TYPES,
    TINKER_PROXY_MAX_CONTEXT_TOKENS,
    TINKER_PROXY_MAX_TOKENS,
    build_dataset_config,
    build_job_config,
)
from backend.e2b_eval.__main__ import load_task_ids


class E2BEvalDatasetConfigTest(unittest.TestCase):
    def test_remote_dataset_name_stays_name_config(self) -> None:
        cfg = build_dataset_config("swe-bench/swe-bench-verified", 100)

        self.assertEqual(cfg.name, "swe-bench/swe-bench-verified")
        self.assertIsNone(cfg.path)
        self.assertEqual(cfg.n_tasks, 100)

    def test_harbor_registry_dataset_name_stays_name_config(self) -> None:
        cfg = build_dataset_config("gpqa-diamond", 198)

        self.assertEqual(cfg.name, "gpqa-diamond")
        self.assertIsNone(cfg.path)
        self.assertEqual(cfg.n_tasks, 198)

    def test_aime_registry_dataset_name_stays_name_config(self) -> None:
        cfg = build_dataset_config("aime", 60)

        self.assertEqual(cfg.name, "aime")
        self.assertIsNone(cfg.path)
        self.assertEqual(cfg.n_tasks, 60)

    def test_existing_local_dataset_uses_path_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "local_dataset"
            path.mkdir()

            cfg = build_dataset_config(str(path), 100)

            self.assertEqual(cfg.path, path)
            self.assertIsNone(cfg.name)
            self.assertEqual(cfg.n_tasks, 100)

    def test_selected_task_ids_are_passed_to_harbor(self) -> None:
        cfg = build_dataset_config(
            "swe-bench/swe-bench-verified",
            100,
            ["django__django-123", "sympy__sympy-456"],
        )

        self.assertEqual(
            cfg.task_names,
            ["django__django-123", "sympy__sympy-456"],
        )
        self.assertEqual(cfg.n_tasks, 2)

    def test_load_task_ids_validates_json_list(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "task_ids.json"
            path.write_text(json.dumps(["task-a", "task-b"]), encoding="utf-8")

            self.assertEqual(load_task_ids(path), ["task-a", "task-b"])

            path.write_text(json.dumps(["task-a", "task-a"]), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate task ID"):
                load_task_ids(path)

    def test_terminus_2_job_config_uses_direct_harbor_kwargs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {}, clear=True):
            tmp_path = Path(tmp)
            cfg = build_job_config(
                job_name="job",
                jobs_dir=tmp_path / "jobs",
                model_path="tinker://checkpoint",
                proxy_url="https://proxy.example",
                config_path=tmp_path / "agent_config.yaml",
                harbor_dataset="terminal-bench/terminal-bench-2",
                harbor_agent="terminus-2",
                agent_config_profile="terminus_2",
                n_tasks=89,
                n_concurrent=8,
                step_limit=200,
                access_key="secret",
            )

        agent = cfg.agents[0]
        self.assertEqual(agent.name, "terminus-2")
        self.assertEqual(agent.model_name, "openai/tinker://checkpoint")
        self.assertNotIn("config_file", agent.kwargs)
        self.assertEqual(agent.kwargs["api_base"], "https://proxy.example/v1")
        self.assertEqual(agent.kwargs["parser_name"], "json")
        self.assertEqual(agent.kwargs["max_turns"], 200)
        self.assertEqual(agent.kwargs["llm_kwargs"], {"api_key": "secret"})
        self.assertEqual(
            agent.kwargs["model_info"]["max_input_tokens"],
            TINKER_PROXY_MAX_CONTEXT_TOKENS,
        )
        self.assertEqual(
            agent.kwargs["llm_call_kwargs"]["max_tokens"],
            TINKER_PROXY_MAX_TOKENS,
        )
        self.assertEqual(cfg.datasets[0].name, "terminal-bench/terminal-bench-2")
        self.assertEqual(cfg.datasets[0].n_tasks, 89)
        self.assertEqual(cfg.n_concurrent_trials, 8)

    def test_job_config_limits_eval_to_selected_task_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {}, clear=True):
            tmp_path = Path(tmp)
            cfg = build_job_config(
                job_name="job",
                jobs_dir=tmp_path / "jobs",
                model_path="tinker://checkpoint",
                proxy_url="https://proxy.example",
                config_path=tmp_path / "agent_config.yaml",
                harbor_dataset="swe-bench/swe-bench-verified",
                harbor_agent="mini-swe-agent",
                agent_config_profile="mini_swe_agent",
                n_tasks=100,
                n_concurrent=8,
                step_limit=200,
                access_key="secret",
                task_ids=["django__django-123"],
            )

        self.assertEqual(cfg.datasets[0].task_names, ["django__django-123"])
        self.assertEqual(cfg.datasets[0].n_tasks, 1)

    def test_job_config_keeps_infra_retries_disabled_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {}, clear=True):
            tmp_path = Path(tmp)
            cfg = build_job_config(
                job_name="job",
                jobs_dir=tmp_path / "jobs",
                model_path="tinker://checkpoint",
                proxy_url="https://proxy.example",
                config_path=tmp_path / "agent_config.yaml",
                access_key="secret",
            )

        self.assertEqual(cfg.retry.max_retries, 0)
        self.assertIsNone(cfg.retry.include_exceptions)

    def test_job_config_retries_only_allowlisted_infra_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {}, clear=True):
            tmp_path = Path(tmp)
            cfg = build_job_config(
                job_name="job",
                jobs_dir=tmp_path / "jobs",
                model_path="tinker://checkpoint",
                proxy_url="https://proxy.example",
                config_path=tmp_path / "agent_config.yaml",
                access_key="secret",
                infra_retries=1,
            )

        self.assertEqual(cfg.retry.max_retries, 1)
        self.assertEqual(
            cfg.retry.include_exceptions,
            set(RETRYABLE_INFRA_EXCEPTION_TYPES),
        )
        self.assertEqual(cfg.retry.min_wait_sec, 10)
        self.assertEqual(cfg.retry.max_wait_sec, 30)

    def test_job_config_rejects_negative_infra_retries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {}, clear=True):
            tmp_path = Path(tmp)
            with self.assertRaisesRegex(ValueError, "infra_retries must be non-negative"):
                build_job_config(
                    job_name="job",
                    jobs_dir=tmp_path / "jobs",
                    model_path="tinker://checkpoint",
                    proxy_url="https://proxy.example",
                    config_path=tmp_path / "agent_config.yaml",
                    access_key="secret",
                    infra_retries=-1,
                )

    def test_gpqa_diamond_job_config_uses_terminus_2_registry_dataset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {}, clear=True):
            tmp_path = Path(tmp)
            cfg = build_job_config(
                job_name="job",
                jobs_dir=tmp_path / "jobs",
                model_path="tinker://checkpoint",
                proxy_url="https://proxy.example",
                config_path=tmp_path / "agent_config.yaml",
                harbor_dataset="gpqa-diamond",
                harbor_agent="terminus-2",
                agent_config_profile="terminus_2",
                n_tasks=198,
                n_concurrent=32,
                step_limit=200,
                access_key="secret",
            )

        agent = cfg.agents[0]
        self.assertEqual(agent.name, "terminus-2")
        self.assertEqual(agent.kwargs["api_base"], "https://proxy.example/v1")
        self.assertEqual(agent.kwargs["max_turns"], 200)
        self.assertEqual(cfg.datasets[0].name, "gpqa-diamond")
        self.assertEqual(cfg.datasets[0].n_tasks, 198)
        self.assertEqual(cfg.n_concurrent_trials, 32)

    def test_aime_job_config_uses_terminus_2_registry_dataset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {}, clear=True):
            tmp_path = Path(tmp)
            cfg = build_job_config(
                job_name="job",
                jobs_dir=tmp_path / "jobs",
                model_path="tinker://checkpoint",
                proxy_url="https://proxy.example",
                config_path=tmp_path / "agent_config.yaml",
                harbor_dataset="aime",
                harbor_agent="terminus-2",
                agent_config_profile="terminus_2",
                n_tasks=60,
                n_concurrent=32,
                step_limit=200,
                access_key="secret",
            )

        agent = cfg.agents[0]
        self.assertEqual(agent.name, "terminus-2")
        self.assertEqual(agent.kwargs["api_base"], "https://proxy.example/v1")
        self.assertEqual(agent.kwargs["max_turns"], 200)
        self.assertEqual(cfg.datasets[0].name, "aime")
        self.assertEqual(cfg.datasets[0].n_tasks, 60)
        self.assertEqual(cfg.n_concurrent_trials, 32)


if __name__ == "__main__":
    unittest.main()
