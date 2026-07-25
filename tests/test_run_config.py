from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path


def _load_validator():
    path = Path(__file__).resolve().parents[1] / "runner" / "lib" / "validate_agent_run_config.py"
    spec = importlib.util.spec_from_file_location("validate_agent_run_config", path)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class RunConfigTest(unittest.TestCase):
    def setUp(self) -> None:
        self.module = _load_validator()

    def test_missing_run_config_uses_tinker_defaults(self) -> None:
        config, errors = self.module.load_and_validate(Path("/tmp/rsibench-data-missing-run-config.json"))
        self.assertEqual(errors, [])
        self.assertEqual(config["train_max_steps"], 1)
        self.assertEqual(config["train_lora_rank"], 8)
        self.assertEqual(config["tinker_proxy_max_context_tokens"], 65536)
        self.assertEqual(config["tinker_proxy_max_tokens"], 4096)
        self.assertEqual(config["tinker_temperature"], 1.0)
        self.assertEqual(config["tinker_top_p"], 0.95)
        self.assertEqual(config["tinker_top_k"], 20)
        self.assertEqual(config["eval_step_limit"], 200)
        self.assertEqual(config["mini_swe_step_limit"], 200)
        self.assertEqual(config["n_concurrent"], 32)
        self.assertEqual(config["eval_timeout_sec"], 0)

    def test_run_config_accepts_tinker_training_knobs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "run_config.json"
            path.write_text(
                json.dumps(
                    {
                        "train_max_steps": 10,
                        "train_max_length": 8192,
                        "train_learning_rate": "5e-5",
                        "train_batch_size": 2,
                        "train_gradient_accumulation_steps": 4,
                        "train_weight_decay": 0.01,
                        "train_grad_clip_norm": 1.0,
                        "train_lora_rank": 32,
                        "train_seed": 123,
                        "train_on_all_assistant": True,
                    }
                ),
                encoding="utf-8",
            )
            config, errors = self.module.load_and_validate(path)
        self.assertEqual(errors, [])
        self.assertEqual(config["train_learning_rate"], "5e-5")
        self.assertEqual(config["train_batch_size"], 2)
        self.assertEqual(config["train_lora_rank"], 32)
        self.assertTrue(config["train_on_all_assistant"])

    def test_run_config_accepts_proxy_and_eval_knobs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "run_config.json"
            path.write_text(
                json.dumps(
                    {
                        "train_max_steps": 1,
                        "tinker_proxy_max_context_tokens": 65536,
                        "tinker_proxy_max_prompt_tokens": 61439,
                        "tinker_proxy_max_tokens": 4096,
                        "tinker_temperature": 1.0,
                        "tinker_top_p": 0.95,
                        "tinker_top_k": 20,
                        "eval_step_limit": 200,
                        "n_concurrent": 32,
                        "n_tasks": 10,
                        "eval_timeout_sec": 0,
                    }
                ),
                encoding="utf-8",
            )
            config, errors = self.module.load_and_validate(path)
        self.assertEqual(errors, [])
        self.assertEqual(config["n_concurrent"], 32)
        self.assertEqual(config["n_tasks"], 10)
        self.assertEqual(config["eval_step_limit"], 200)
        self.assertEqual(config["mini_swe_step_limit"], 200)

    def test_run_config_accepts_legacy_mini_swe_step_limit_alias(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "run_config.json"
            path.write_text(json.dumps({"mini_swe_step_limit": 200}), encoding="utf-8")
            config, errors = self.module.load_and_validate(path)
        self.assertEqual(errors, [])
        self.assertEqual(config["eval_step_limit"], 200)
        self.assertEqual(config["mini_swe_step_limit"], 200)

    def test_run_config_rejects_eval_hyperparameter_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "run_config.json"
            path.write_text(
                json.dumps(
                    {
                        "tinker_proxy_max_context_tokens": 32768,
                        "tinker_proxy_max_prompt_tokens": 32000,
                        "tinker_proxy_max_tokens": 2048,
                        "tinker_temperature": 0.0,
                        "tinker_top_p": 1.0,
                        "tinker_top_k": -1,
                        "eval_step_limit": 0,
                    }
                ),
                encoding="utf-8",
            )
            _, errors = self.module.load_and_validate(path)
        self.assertTrue(any("tinker_proxy_max_context_tokens is fixed at 65536" in error for error in errors))
        self.assertTrue(any("tinker_proxy_max_prompt_tokens is fixed at 61439" in error for error in errors))
        self.assertTrue(any("tinker_proxy_max_tokens is fixed at 4096" in error for error in errors))
        self.assertTrue(any("tinker_temperature is fixed at 1.0" in error for error in errors))
        self.assertTrue(any("tinker_top_p is fixed at 0.95" in error for error in errors))
        self.assertTrue(any("tinker_top_k is fixed at 20" in error for error in errors))
        self.assertTrue(any("eval_step_limit is fixed at 200" in error for error in errors))

    def test_run_config_rejects_unknown_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "run_config.json"
            path.write_text(
                json.dumps({"train_max_steps": 1, "unsupported_runtime": "x"}),
                encoding="utf-8",
            )
            _, errors = self.module.load_and_validate(path)
        self.assertTrue(any("unsupported run_config key: unsupported_runtime" in error for error in errors))

    def test_run_config_rejects_non_power_of_two_concurrency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "run_config.json"
            path.write_text(
                json.dumps({"train_max_steps": 1, "n_concurrent": 3}),
                encoding="utf-8",
            )
            _, errors = self.module.load_and_validate(path)
        self.assertTrue(any("n_concurrent must be one of" in error for error in errors))

    def test_run_config_rejects_prompt_window_larger_than_context(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "run_config.json"
            path.write_text(
                json.dumps(
                    {
                        "train_max_steps": 1,
                        "tinker_proxy_max_context_tokens": 8192,
                        "tinker_proxy_max_prompt_tokens": 9000,
                    }
                ),
                encoding="utf-8",
            )
            _, errors = self.module.load_and_validate(path)
        self.assertTrue(any("cannot exceed" in error for error in errors))

    def test_run_config_rejects_lengths_above_64k(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "run_config.json"
            path.write_text(
                json.dumps(
                    {
                        "train_max_length": 65537,
                        "tinker_proxy_max_context_tokens": 65537,
                        "tinker_proxy_max_prompt_tokens": 65537,
                    }
                ),
                encoding="utf-8",
            )
            _, errors = self.module.load_and_validate(path)
        self.assertTrue(any("train_max_length must be between 1024 and 65536" in error for error in errors))
        self.assertTrue(
            any("tinker_proxy_max_context_tokens must be between 4096 and 65536" in error for error in errors)
        )
        self.assertTrue(
            any("tinker_proxy_max_prompt_tokens must be between 1024 and 65536" in error for error in errors)
        )

    def test_official_eval_mode_rejects_smaller_eval_shape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "run_config.json"
            path.write_text(
                json.dumps({"n_tasks": 4, "n_concurrent": 2, "eval_timeout_sec": 120}),
                encoding="utf-8",
            )
            old_env = {
                key: os.environ.get(key)
                for key in (
                    "DGB_FORCE_OFFICIAL_EVAL",
                    "DGB_OFFICIAL_EVAL_N_TASKS",
                    "DGB_OFFICIAL_EVAL_N_CONCURRENT",
                    "DGB_OFFICIAL_EVAL_STEP_LIMIT",
                )
            }
            try:
                os.environ["DGB_FORCE_OFFICIAL_EVAL"] = "1"
                os.environ["DGB_OFFICIAL_EVAL_N_TASKS"] = "100"
                os.environ["DGB_OFFICIAL_EVAL_N_CONCURRENT"] = "32"
                os.environ["DGB_OFFICIAL_EVAL_STEP_LIMIT"] = "200"
                _, errors = self.module.load_and_validate(path)
            finally:
                for key, value in old_env.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value
        self.assertTrue(any("n_tasks is fixed at 100" in error for error in errors))
        self.assertTrue(any("n_concurrent is fixed at 32" in error for error in errors))
        self.assertTrue(any("eval_timeout_sec is fixed at 0" in error for error in errors))

    def test_official_eval_mode_uses_benchmark_step_limit_default(self) -> None:
        old_env = {
            key: os.environ.get(key)
            for key in (
                "DGB_FORCE_OFFICIAL_EVAL",
                "DGB_OFFICIAL_EVAL_STEP_LIMIT",
            )
        }
        try:
            os.environ["DGB_FORCE_OFFICIAL_EVAL"] = "1"
            os.environ["DGB_OFFICIAL_EVAL_STEP_LIMIT"] = "150"
            config, errors = self.module.load_and_validate(Path("/tmp/rsibench-data-missing-run-config.json"))
        finally:
            for key, value in old_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        self.assertEqual(errors, [])
        self.assertEqual(config["eval_step_limit"], 150)
        self.assertEqual(config["mini_swe_step_limit"], 150)


if __name__ == "__main__":
    unittest.main()
