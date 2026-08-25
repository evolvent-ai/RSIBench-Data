from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LIB_DIR = Path(__file__).resolve().parents[1] / "runner" / "lib"
sys.path.insert(0, str(LIB_DIR))

from manage_attempt_state import release_attempt, reserve_attempt


class AttemptStateTest(unittest.TestCase):
    def make_state(self, root: Path, budget: float = 10.0) -> Path:
        path = root / "runner_state" / "budget_state.json"
        path.parent.mkdir(parents=True)
        path.write_text(
            json.dumps(
                {
                    "started_at": 1,
                    "budget": {
                        "wall_time_budget_sec": 1000,
                        "tinker_cost_budget_usd": budget,
                    },
                    "iterations": [],
                    "active_attempts": [],
                    "estimated_tinker_usd_used": 0.0,
                    "remaining_tinker_cost_usd": budget,
                }
            ),
            encoding="utf-8",
        )
        return path

    def test_different_owners_reserve_in_parallel_but_same_owner_cannot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = self.make_state(Path(tmp))
            reserve_attempt(
                state_path,
                attempt_id="agent1_001",
                attempt_run_id="run-agent1_001",
                owner_id="agent1",
                reserved_usd=4.0,
                pid=os.getpid(),
            )
            reserve_attempt(
                state_path,
                attempt_id="agent2_001",
                attempt_run_id="run-agent2_001",
                owner_id="agent2",
                reserved_usd=4.0,
                pid=os.getpid(),
            )

            with self.assertRaisesRegex(ValueError, "owner already has"):
                reserve_attempt(
                    state_path,
                    attempt_id="agent1_002",
                    attempt_run_id="run-agent1_002",
                    owner_id="agent1",
                    reserved_usd=1.0,
                    pid=os.getpid(),
                )
            with self.assertRaisesRegex(ValueError, "unreserved"):
                reserve_attempt(
                    state_path,
                    attempt_id="agent3_001",
                    attempt_run_id="run-agent3_001",
                    owner_id="agent3",
                    reserved_usd=3.0,
                    pid=os.getpid(),
                )

            state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(len(state["active_attempts"]), 2)
            self.assertEqual(state["reserved_tinker_usd"], 8.0)
            self.assertEqual(state["remaining_tinker_cost_usd"], 2.0)

            release_attempt(state_path, "run-agent1_001")
            state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(state["remaining_tinker_cost_usd"], 6.0)

    def test_closed_admissions_reject_new_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = self.make_state(Path(tmp))
            state = json.loads(state_path.read_text(encoding="utf-8"))
            state["attempt_admissions_closed"] = True
            state_path.write_text(json.dumps(state), encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "manager is finalizing"):
                reserve_attempt(
                    state_path,
                    attempt_id="a1",
                    attempt_run_id="run-a1",
                    owner_id="default",
                    reserved_usd=1.0,
                    pid=os.getpid(),
                )

    def test_concurrent_reservations_do_not_lose_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = self.make_state(Path(tmp), budget=20.0)
            processes = []
            for index in range(6):
                processes.append(
                    subprocess.Popen(
                        [
                            sys.executable,
                            str(LIB_DIR / "manage_attempt_state.py"),
                            "reserve",
                            "--budget-state",
                            str(state_path),
                            "--attempt-id",
                            f"agent{index}_001",
                            "--attempt-run-id",
                            f"run-agent{index}_001",
                            "--owner-id",
                            f"agent{index}",
                            "--reserved-usd",
                            "1",
                            "--pid",
                            str(os.getpid()),
                        ]
                    )
                )
            self.assertEqual([process.wait() for process in processes], [0] * 6)

            state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(len(state["active_attempts"]), 6)
            self.assertEqual(state["reserved_tinker_usd"], 6.0)
            self.assertEqual(state["remaining_tinker_cost_usd"], 14.0)

    def test_concurrent_completions_do_not_lose_iterations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state_path = self.make_state(root, budget=20.0)
            processes = []
            for index in range(4):
                attempt_id = f"agent{index}_001"
                attempt_run_id = f"run-{attempt_id}"
                attempt_dir = root / "agent_workspace" / "attempts" / attempt_id
                run_dir = root / "runs" / attempt_run_id
                result_path = run_dir / "harbor" / "jobs" / "job" / "result.json"
                attempt_dir.mkdir(parents=True)
                result_path.parent.mkdir(parents=True)
                (attempt_dir / "run_config.json").write_text("{}", encoding="utf-8")
                (run_dir / "tinker_train_metadata.json").write_text(
                    json.dumps({"estimated_train_usd": 1.0}),
                    encoding="utf-8",
                )
                (run_dir / "tinker_cost_estimate.json").write_text(
                    json.dumps({"estimated_total_usd": 0.5}),
                    encoding="utf-8",
                )
                result_path.write_text(json.dumps({"mean": index / 10}), encoding="utf-8")
                reserve_attempt(
                    state_path,
                    attempt_id=attempt_id,
                    attempt_run_id=attempt_run_id,
                    owner_id=f"agent{index}",
                    reserved_usd=1.0,
                    pid=os.getpid(),
                )
                processes.append(
                    subprocess.Popen(
                        [
                            sys.executable,
                            str(LIB_DIR / "update_budget_state.py"),
                            "--budget-state",
                            str(state_path),
                            "--attempt-id",
                            attempt_id,
                            "--attempt-run-id",
                            attempt_run_id,
                            "--attempt-dir",
                            str(attempt_dir),
                            "--run-dir",
                            str(run_dir),
                            "--return-code",
                            "0",
                        ]
                    )
                )

            self.assertEqual([process.wait() for process in processes], [0] * 4)
            state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(len(state["iterations"]), 4)
            self.assertEqual(state["active_attempts"], [])
            self.assertEqual(state["estimated_tinker_usd_used"], 6.0)
            self.assertEqual(state["remaining_tinker_cost_usd"], 14.0)
            self.assertEqual(state["best_attempt"]["attempt_id"], "agent3_001")


if __name__ == "__main__":
    unittest.main()
