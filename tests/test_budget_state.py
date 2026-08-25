from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


def _load_update_budget_state():
    path = Path(__file__).resolve().parents[1] / "runner" / "lib" / "update_budget_state.py"
    spec = importlib.util.spec_from_file_location("update_budget_state", path)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class BudgetStateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.module = _load_update_budget_state()

    def test_estimate_tinker_cost_reads_train_and_sample_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            run_dir = Path(tmp_dir)
            (run_dir / "tinker_train_metadata.json").write_text(
                json.dumps({"processed_train_tokens": 1000, "estimated_train_usd": 0.2}),
                encoding="utf-8",
            )
            (run_dir / "tinker_cost_estimate.json").write_text(
                json.dumps(
                    {
                        "prompt_tokens": 2000,
                        "completion_tokens": 300,
                        "estimated_total_usd": 0.7,
                    }
                ),
                encoding="utf-8",
            )

            cost = self.module.estimate_tinker_cost(run_dir)

        self.assertEqual(cost["train_tokens"], 1000)
        self.assertEqual(cost["sample_total_tokens"], 2300)
        self.assertAlmostEqual(cost["estimated_total_usd"], 0.9)
        self.assertNotIn("task_ids", cost)

    def test_estimate_tinker_cost_preserves_selected_task_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            run_dir = Path(tmp_dir)
            (run_dir / "tinker_train_metadata.json").write_text("{}", encoding="utf-8")
            (run_dir / "tinker_cost_estimate.json").write_text(
                json.dumps(
                    {
                        "estimated_total_usd": 0.1,
                        "task_ids": ["task-a", "task-b"],
                    }
                ),
                encoding="utf-8",
            )

            cost = self.module.estimate_tinker_cost(run_dir)

        self.assertEqual(cost["task_ids"], ["task-a", "task-b"])

    def test_read_harbor_score_reads_nested_harbor_stats_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            result_path = Path(tmp_dir) / "harbor" / "jobs" / "job-1" / "result.json"
            result_path.parent.mkdir(parents=True)
            result_path.write_text(
                json.dumps(
                    {
                        "stats": {
                            "evals": {
                                "mini-swe-agent__model__benchmark": {
                                    "metrics": [{"mean": 0.25}]
                                }
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )

            self.assertEqual(self.module.read_harbor_score(Path(tmp_dir)), 0.25)

    def test_read_harbor_score_prefers_latest_result(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            old_path = Path(tmp_dir) / "harbor" / "jobs" / "2026-01-01" / "result.json"
            new_path = Path(tmp_dir) / "harbor" / "jobs" / "2026-01-02" / "result.json"
            old_path.parent.mkdir(parents=True)
            new_path.parent.mkdir(parents=True)
            old_path.write_text(json.dumps({"mean": 0.1}), encoding="utf-8")
            new_path.write_text(json.dumps({"mean": 0.9}), encoding="utf-8")

            self.assertEqual(self.module.read_harbor_score(Path(tmp_dir)), 0.9)

    def test_read_harbor_result_records_error_count(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            result_path = Path(tmp_dir) / "harbor" / "jobs" / "job-1" / "result.json"
            result_path.parent.mkdir(parents=True)
            result_path.write_text(
                json.dumps(
                    {
                        "stats": {
                            "n_errors": 1,
                            "evals": {
                                "mini-swe-agent__model__benchmark": {
                                    "metrics": [{"mean": 0.0}],
                                    "n_errors": 1,
                                }
                            },
                        }
                    }
                ),
                encoding="utf-8",
            )

            result = self.module.read_harbor_result(Path(tmp_dir))

        self.assertEqual(result["score"], 0.0)
        self.assertEqual(result["n_errors"], 1)
        self.assertEqual(result["path"], str(result_path))

    def test_attempt_status_allows_scored_harbor_errors(self) -> None:
        self.assertEqual(
            self.module.attempt_status(0, {"path": "result.json", "score": 0.0, "n_errors": 0}),
            "completed",
        )
        self.assertEqual(
            self.module.attempt_status(0, {"path": "result.json", "score": 0.0, "n_errors": 1}),
            "completed",
        )
        self.assertEqual(
            self.module.attempt_status(0, {"path": None, "score": None, "n_errors": None}),
            "failed",
        )
        self.assertEqual(
            self.module.attempt_status(0, {"path": "result.json", "score": None, "n_errors": 1}),
            "failed",
        )

    def test_recompute_best_replaces_stale_best_after_attempt_rerun(self) -> None:
        state = {
            "best_attempt": {
                "attempt_id": "a1",
                "attempt_run_id": "session-a1",
                "harbor_score": 0.9,
            },
            "iterations": [
                {
                    "attempt_id": "a1",
                    "attempt_run_id": "session-a1",
                    "harbor_score": 0.1,
                    "status": "completed",
                },
                {
                    "attempt_id": "a2",
                    "attempt_run_id": "session-a2",
                    "harbor_score": 0.2,
                    "status": "completed",
                },
            ],
        }

        self.module.recompute_best(state)

        self.assertEqual(
            state["best_attempt"],
            {
                "attempt_id": "a2",
                "attempt_run_id": "session-a2",
                "harbor_score": 0.2,
            },
        )

    def test_recompute_best_ignores_failed_attempt_scores(self) -> None:
        state = {
            "iterations": [
                {
                    "attempt_id": "a1",
                    "attempt_run_id": "session-a1",
                    "harbor_score": 0.9,
                    "status": "failed",
                },
                {
                    "attempt_id": "a2",
                    "attempt_run_id": "session-a2",
                    "harbor_score": 0.1,
                    "status": "completed",
                },
            ],
        }

        self.module.recompute_best(state)

        self.assertEqual(
            state["best_attempt"],
            {
                "attempt_id": "a2",
                "attempt_run_id": "session-a2",
                "harbor_score": 0.1,
            },
        )

    def test_recompute_best_ignores_subset_attempt_scores(self) -> None:
        state = {
            "iterations": [
                {
                    "attempt_id": "full",
                    "attempt_run_id": "session-full",
                    "harbor_score": 0.2,
                    "status": "completed",
                },
                {
                    "attempt_id": "subset",
                    "attempt_run_id": "session-subset",
                    "harbor_score": 1.0,
                    "status": "completed",
                    "evaluation_scope": "subset",
                },
            ],
        }

        self.module.recompute_best(state)

        self.assertEqual(state["best_attempt"]["attempt_id"], "full")


if __name__ == "__main__":
    unittest.main()
