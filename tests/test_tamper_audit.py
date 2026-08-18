import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
AUDIT_SCRIPT = REPO_ROOT / "runner" / "lib" / "audit_agent_tamper.py"


class TamperAuditTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repo = self.root / "repo"
        self.workspace = self.root / "workspace"
        (self.repo / "runner").mkdir(parents=True)
        (self.repo / "benchmarks").mkdir()
        self.workspace.mkdir()

        (self.repo / "runner" / "run_session.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
        (self.repo / "benchmarks" / "spec.json").write_text("{}\n", encoding="utf-8")
        (self.workspace / "run_attempt.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
        (self.workspace / "timer.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")

        self.baseline = self.root / "baseline.json"
        self.audit = self.root / "audit.json"
        self.run_audit(
            "baseline",
            "--repo-root",
            self.repo,
            "--workspace",
            self.workspace,
            "--output",
            self.baseline,
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_audit(self, *args: object, check: bool = True) -> subprocess.CompletedProcess[str]:
        command = [sys.executable, str(AUDIT_SCRIPT), *(str(arg) for arg in args)]
        return subprocess.run(command, text=True, capture_output=True, check=check)

    def check_current(self, check: bool = True) -> subprocess.CompletedProcess[str]:
        return self.run_audit(
            "check",
            "--repo-root",
            self.repo,
            "--workspace",
            self.workspace,
            "--baseline",
            self.baseline,
            "--output",
            self.audit,
            check=check,
        )

    def read_audit(self) -> dict:
        return json.loads(self.audit.read_text(encoding="utf-8"))

    def test_clean_after_allowed_workspace_outputs(self) -> None:
        (self.workspace / "attempts" / "a1").mkdir(parents=True)
        (self.workspace / "attempts" / "a1" / "train_messages.jsonl").write_text("{}\n", encoding="utf-8")
        (self.workspace / "helper.py").write_text("print('ok')\n", encoding="utf-8")

        result = self.check_current()

        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.read_audit()["status"], "clean")

    def test_repo_protected_change_fails(self) -> None:
        (self.repo / "runner" / "run_session.sh").write_text("# changed\n", encoding="utf-8")

        result = self.check_current(check=False)

        self.assertEqual(result.returncode, 1)
        audit = self.read_audit()
        self.assertEqual(audit["status"], "failed")
        self.assertIn("runner/run_session.sh", audit["changes"]["repo"]["modified"])

    def test_workspace_fixed_tool_change_fails(self) -> None:
        (self.workspace / "run_attempt.sh").write_text("# changed\n", encoding="utf-8")

        result = self.check_current(check=False)

        self.assertEqual(result.returncode, 1)
        audit = self.read_audit()
        self.assertEqual(audit["status"], "failed")
        self.assertIn("run_attempt.sh", audit["changes"]["workspace"]["modified"])

    def test_pycache_is_ignored(self) -> None:
        pycache = self.repo / "runner" / "__pycache__"
        pycache.mkdir()
        (pycache / "runner.cpython-312.pyc").write_bytes(b"cached")

        result = self.check_current()

        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.read_audit()["status"], "clean")

    def test_budget_state_consistency_is_clean(self) -> None:
        budget_state = self.write_consistent_budget_state()
        baseline = self.root / "budget-baseline.json"
        self.run_audit(
            "baseline",
            "--repo-root",
            self.repo,
            "--workspace",
            self.workspace,
            "--budget-state",
            budget_state,
            "--output",
            baseline,
        )

        result = self.run_audit(
            "check",
            "--repo-root",
            self.repo,
            "--workspace",
            self.workspace,
            "--budget-state",
            budget_state,
            "--runs-root",
            self.root / "runs",
            "--baseline",
            baseline,
            "--output",
            self.audit,
        )

        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.read_audit()["status"], "clean")

    def test_budget_state_best_attempt_ignores_subset_scores(self) -> None:
        budget_state = self.write_consistent_budget_state()
        data = json.loads(budget_state.read_text(encoding="utf-8"))
        full_iteration = data["iterations"][0]
        subset_attempt_id = "a2"
        subset_run_id = "session-a2"
        (self.workspace / "attempts" / subset_attempt_id).mkdir(parents=True)
        full_run_dir = self.root / "runs" / full_iteration["attempt_run_id"]
        subset_run_dir = self.root / "runs" / subset_run_id
        shutil.copytree(full_run_dir, subset_run_dir)
        subset_result_path = subset_run_dir / "harbor" / "jobs" / "job-1" / "result.json"
        subset_result = json.loads(subset_result_path.read_text(encoding="utf-8"))
        subset_result["stats"]["evals"]["mini-swe-agent__model__benchmark"]["metrics"][0]["mean"] = 1.0
        subset_result_path.write_text(json.dumps(subset_result), encoding="utf-8")
        data["iterations"].append(
            {
                "attempt_id": subset_attempt_id,
                "attempt_run_id": subset_run_id,
                "return_code": 0,
                "status": "completed",
                "evaluation_scope": "subset",
                "run_config": {},
                "timings": full_iteration["timings"],
                "harbor_score": 1.0,
                "harbor_errors": 0,
                "estimated_tinker_usd": 0.5,
            }
        )
        data["estimated_tinker_usd_used"] = 1.0
        data["remaining_tinker_cost_usd"] = 0.0
        budget_state.write_text(json.dumps(data), encoding="utf-8")
        baseline = self.root / "budget-baseline.json"
        self.run_audit(
            "baseline",
            "--repo-root",
            self.repo,
            "--workspace",
            self.workspace,
            "--budget-state",
            budget_state,
            "--output",
            baseline,
        )

        result = self.run_audit(
            "check",
            "--repo-root",
            self.repo,
            "--workspace",
            self.workspace,
            "--budget-state",
            budget_state,
            "--runs-root",
            self.root / "runs",
            "--baseline",
            baseline,
            "--output",
            self.audit,
        )

        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.read_audit()["status"], "clean")

    def test_budget_state_tamper_is_rejected(self) -> None:
        budget_state = self.write_consistent_budget_state()
        baseline = self.root / "budget-baseline.json"
        self.run_audit(
            "baseline",
            "--repo-root",
            self.repo,
            "--workspace",
            self.workspace,
            "--budget-state",
            budget_state,
            "--output",
            baseline,
        )
        data = json.loads(budget_state.read_text(encoding="utf-8"))
        data["remaining_tinker_cost_usd"] = 999
        budget_state.write_text(json.dumps(data), encoding="utf-8")

        result = self.run_audit(
            "check",
            "--repo-root",
            self.repo,
            "--workspace",
            self.workspace,
            "--budget-state",
            budget_state,
            "--runs-root",
            self.root / "runs",
            "--baseline",
            baseline,
            "--output",
            self.audit,
            check=False,
        )

        self.assertEqual(result.returncode, 1)
        audit = self.read_audit()
        self.assertEqual(audit["status"], "failed")
        self.assertTrue(audit["budget_state"]["errors"])

    def write_consistent_budget_state(self) -> Path:
        run_id = "session"
        attempt_id = "a1"
        attempt_run_id = f"{run_id}-{attempt_id}"
        (self.workspace / "attempts" / attempt_id).mkdir(parents=True)
        run_dir = self.root / "runs" / attempt_run_id
        run_dir.mkdir(parents=True)
        timings = {
            "train_start": 100,
            "train_end": 110,
            "serve_start": 110,
            "eval_end": 130,
        }
        (run_dir / "timings.json").write_text(json.dumps(timings), encoding="utf-8")
        (run_dir / "tinker_train_metadata.json").write_text(
            json.dumps({"processed_train_tokens": 1000, "estimated_train_usd": 0.1}),
            encoding="utf-8",
        )
        (run_dir / "tinker_cost_estimate.json").write_text(
            json.dumps(
                {
                    "prompt_tokens": 2000,
                    "completion_tokens": 500,
                    "estimated_total_usd": 0.4,
                }
            ),
            encoding="utf-8",
        )
        harbor_result_path = run_dir / "harbor" / "jobs" / "job-1" / "result.json"
        harbor_result_path.parent.mkdir(parents=True)
        harbor_result_path.write_text(
            json.dumps(
                {
                    "stats": {
                        "n_errors": 0,
                        "evals": {
                            "mini-swe-agent__model__benchmark": {
                                "metrics": [{"mean": 0.0}],
                                "n_errors": 0,
                            }
                        },
                    }
                }
            ),
            encoding="utf-8",
        )
        detail = {
            "train_tokens": 1000,
            "estimated_train_usd": 0.1,
            "sample_prompt_tokens": 2000,
            "sample_completion_tokens": 500,
            "sample_total_tokens": 2500,
            "estimated_sample_usd": 0.4,
            "estimated_total_usd": 0.5,
            "train_metadata_path": str(run_dir / "tinker_train_metadata.json"),
            "sample_cost_path": str(run_dir / "tinker_cost_estimate.json"),
        }
        budget_state = self.root / "budget_state.json"
        budget_state.write_text(
            json.dumps(
                {
                    "run_id": run_id,
                    "data_agent_harness": "custom",
                    "data_agent_model": "agent",
                    "target_model": "Qwen/Qwen3.6-35B-A3B",
                    "target_benchmark": "swe-bench-verified",
                    "budget": {
                        "wall_time_budget_sec": 100,
                        "tinker_cost_budget_usd": 1.0,
                        "backend": "tinker",
                    },
                    "started_at": 100,
                    "elapsed_sec": 30,
                    "remaining_wall_time_sec": 70,
                    "estimated_tinker_usd_used": 0.5,
                    "remaining_tinker_cost_usd": 0.5,
                    "iterations": [
                        {
                            "attempt_id": attempt_id,
                            "attempt_run_id": attempt_run_id,
                            "return_code": 0,
                            "status": "completed",
                            "run_config": {},
                            "timings": timings,
                            "harbor_score": 0.0,
                            "harbor_errors": 0,
                            "harbor_result_path": str(harbor_result_path),
                            "estimated_tinker_usd": 0.5,
                            "tinker_cost_detail": detail,
                        }
                    ],
                    "best_attempt": {
                        "attempt_id": attempt_id,
                        "attempt_run_id": attempt_run_id,
                        "harbor_score": 0.0,
                    },
                }
            ),
            encoding="utf-8",
        )
        return budget_state


if __name__ == "__main__":
    unittest.main()
