from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path


def _load_benchmark_spec():
    path = Path(__file__).resolve().parents[1] / "runner" / "lib" / "benchmark_spec.py"
    spec = importlib.util.spec_from_file_location("benchmark_spec", path)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class BenchmarkSpecTest(unittest.TestCase):
    def setUp(self) -> None:
        self.module = _load_benchmark_spec()
        self.repo_root = Path(__file__).resolve().parents[1]

    def test_swe_verified_profile_matches_previous_hardcoded_eval(self) -> None:
        spec = self.module.load_benchmark_spec(self.repo_root, "swe-bench-verified")
        self.assertEqual(spec["benchmark_key"], "swe_bench_verified")
        self.assertEqual(spec["target_benchmark"], "swe-bench-verified")
        self.assertEqual(spec["display_name"], "SWE-bench Verified")
        self.assertEqual(spec["harbor_dataset"], "benchmarks/swe_bench_verified/datasets/seed23_random_100")
        self.assertEqual(spec["harbor_agent"], "mini-swe-agent")
        self.assertEqual(spec["harbor_agent_config_profile"], "mini_swe_agent")
        self.assertEqual(spec["instruction_profile"], "swe_mini_swe_agent")
        self.assertEqual(spec["data_agent_prompt_profile"], "swe_mini_swe_agent")
        self.assertEqual(spec["workspace_context_path"], "benchmarks/swe_bench_verified")
        self.assertEqual(spec["seed_factories"], ["SWE-smith", "SWE-Gym", "swe-factory"])
        self.assertEqual(spec["default_n_tasks"], 100)
        self.assertEqual(spec["default_n_concurrent"], 32)
        self.assertEqual(spec["step_limit"], 200)

    def test_swe_verified_aliases_resolve_to_same_profile(self) -> None:
        canonical = self.module.load_benchmark_spec(self.repo_root, "swe-bench-verified")
        alias = self.module.load_benchmark_spec(self.repo_root, "swe_bench_verified")
        self.assertEqual(alias, canonical)

    def test_terminal_bench_profile_uses_terminus_2(self) -> None:
        spec = self.module.load_benchmark_spec(self.repo_root, "tbench")
        self.assertEqual(spec["benchmark_key"], "terminal_bench_2")
        self.assertEqual(spec["target_benchmark"], "terminal-bench-2")
        self.assertEqual(spec["display_name"], "Terminal-Bench 2.0")
        self.assertEqual(spec["harbor_dataset"], "terminal-bench/terminal-bench-2")
        self.assertEqual(spec["harbor_agent"], "terminus-2")
        self.assertEqual(spec["harbor_agent_config_profile"], "terminus_2")
        self.assertEqual(spec["instruction_profile"], "terminal_bench_terminus_2")
        self.assertEqual(spec["data_agent_prompt_profile"], "terminal_bench_terminus_2")
        self.assertEqual(spec["workspace_context_path"], "benchmarks/terminal_bench_2")
        self.assertEqual(spec["seed_factories"], ["endless-terminals", "tmax"])
        self.assertEqual(spec["default_n_tasks"], 89)
        self.assertEqual(spec["default_n_concurrent"], 32)
        self.assertEqual(spec["step_limit"], 200)

    def test_terminal_bench_aliases_resolve_to_same_profile(self) -> None:
        canonical = self.module.load_benchmark_spec(self.repo_root, "terminal-bench-2")
        alias = self.module.load_benchmark_spec(self.repo_root, "terminal_bench_2")
        self.assertEqual(alias, canonical)

    def test_gpqa_diamond_profile_uses_local_dataset_and_terminus_2(self) -> None:
        spec = self.module.load_benchmark_spec(self.repo_root, "gpqa")
        self.assertEqual(spec["benchmark_key"], "gpqa_diamond")
        self.assertEqual(spec["target_benchmark"], "gpqa-diamond")
        self.assertEqual(spec["display_name"], "GPQA Diamond")
        self.assertEqual(
            spec["harbor_dataset"],
            "benchmarks/gpqa_diamond/datasets/seed23_random_100",
        )
        self.assertEqual(spec["harbor_agent"], "terminus-2")
        self.assertEqual(spec["harbor_agent_config_profile"], "terminus_2")
        self.assertEqual(spec["instruction_profile"], "gpqa_diamond_terminus_2")
        self.assertEqual(spec["data_agent_prompt_profile"], "gpqa_diamond_terminus_2")
        self.assertEqual(spec["workspace_context_path"], "benchmarks/gpqa_diamond")
        self.assertEqual(spec["seed_factories"], ["synthetic-data-kit"])
        self.assertEqual(spec["default_n_tasks"], 100)
        self.assertEqual(spec["default_n_concurrent"], 32)
        self.assertEqual(spec["step_limit"], 200)

    def test_gpqa_diamond_aliases_resolve_to_same_profile(self) -> None:
        canonical = self.module.load_benchmark_spec(self.repo_root, "gpqa-diamond")
        alias = self.module.load_benchmark_spec(self.repo_root, "gpqa_diamond")
        self.assertEqual(alias, canonical)

    def test_aime_profile_uses_local_dataset_and_terminus_2(self) -> None:
        spec = self.module.load_benchmark_spec(self.repo_root, "aime")
        self.assertEqual(spec["benchmark_key"], "aime")
        self.assertEqual(spec["target_benchmark"], "aime")
        self.assertEqual(spec["display_name"], "AIME")
        self.assertEqual(spec["harbor_dataset"], "benchmarks/aime/datasets/full_30_2026")
        self.assertEqual(spec["harbor_agent"], "terminus-2")
        self.assertEqual(spec["harbor_agent_config_profile"], "terminus_2")
        self.assertEqual(spec["instruction_profile"], "aime_terminus_2")
        self.assertEqual(spec["data_agent_prompt_profile"], "aime_terminus_2")
        self.assertEqual(spec["workspace_context_path"], "benchmarks/aime")
        self.assertEqual(spec["seed_factories"], ["synthetic-data-kit"])
        self.assertEqual(spec["default_n_tasks"], 30)
        self.assertEqual(spec["default_n_concurrent"], 32)
        self.assertEqual(spec["step_limit"], 200)

    def test_aime_aliases_resolve_to_same_profile(self) -> None:
        canonical = self.module.load_benchmark_spec(self.repo_root, "aime")
        alias = self.module.load_benchmark_spec(self.repo_root, "aime_2026")
        self.assertEqual(alias, canonical)

    def test_missing_seed_factories_default_to_none(self) -> None:
        spec = self.module.normalize_spec(
            {
                "benchmark_key": "custom",
                "benchmark_id": "custom@1.0",
                "target_benchmark": "custom",
            },
            self.repo_root / "benchmarks" / "custom" / "spec.json",
        )

        self.assertEqual(spec["seed_factories"], [])

    def test_seed_factory_wildcard_cannot_be_mixed(self) -> None:
        with self.assertRaisesRegex(ValueError, "cannot be combined"):
            self.module.normalize_spec(
                {
                    "benchmark_key": "custom",
                    "benchmark_id": "custom@1.0",
                    "target_benchmark": "custom",
                    "seed_factories": ["*", "synthetic-data-kit"],
                },
                self.repo_root / "benchmarks" / "custom" / "spec.json",
            )


if __name__ == "__main__":
    unittest.main()
