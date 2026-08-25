from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


def _load_validator():
    path = Path(__file__).resolve().parents[1] / "runner" / "lib" / "validate_final_selection.py"
    spec = importlib.util.spec_from_file_location("validate_final_selection", path)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class FinalSelectionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.module = _load_validator()

    def make_workspace(self, tmp: str, attempt_id: str = "a1") -> tuple[Path, Path]:
        root = Path(tmp)
        workspace = root / "agent_workspace"
        attempt_dir = workspace / "attempts" / attempt_id
        attempt_dir.mkdir(parents=True)
        budget_state = root / "budget_state.json"
        return workspace, budget_state

    def write_budget_state(self, path: Path, iterations: list[dict]) -> None:
        path.write_text(
            json.dumps({"run_id": "session", "iterations": iterations}),
            encoding="utf-8",
        )

    def test_completed_attempt_is_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace, budget_state = self.make_workspace(tmp)
            self.write_budget_state(
                budget_state,
                [
                    {
                        "attempt_id": "a1",
                        "attempt_run_id": "session-a1",
                        "status": "completed",
                        "return_code": 0,
                    }
                ],
            )

            iteration = self.module.validate_attempt_selection(workspace, budget_state, "a1")

        self.assertEqual(iteration["attempt_run_id"], "session-a1")

    def test_unrun_attempt_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace, budget_state = self.make_workspace(tmp)
            self.write_budget_state(budget_state, [])

            with self.assertRaisesRegex(ValueError, "was not run"):
                self.module.validate_attempt_selection(workspace, budget_state, "a1")

    def test_failed_attempt_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace, budget_state = self.make_workspace(tmp)
            self.write_budget_state(
                budget_state,
                [
                    {
                        "attempt_id": "a1",
                        "attempt_run_id": "session-a1",
                        "status": "failed",
                        "return_code": 1,
                    }
                ],
            )

            with self.assertRaisesRegex(ValueError, "did not complete successfully"):
                self.module.validate_attempt_selection(workspace, budget_state, "a1")

    def test_invalid_attempt_id_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace, budget_state = self.make_workspace(tmp, "bad")
            self.write_budget_state(budget_state, [])

            with self.assertRaisesRegex(ValueError, "attempt_id may only contain"):
                self.module.validate_attempt_selection(workspace, budget_state, "../bad")

    def test_subset_attempt_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace, budget_state = self.make_workspace(tmp)
            self.write_budget_state(
                budget_state,
                [
                    {
                        "attempt_id": "a1",
                        "attempt_run_id": "session-a1",
                        "status": "completed",
                        "return_code": 0,
                        "evaluation_scope": "subset",
                    }
                ],
            )

            with self.assertRaisesRegex(ValueError, "diagnostic subset"):
                self.module.validate_attempt_selection(workspace, budget_state, "a1")


if __name__ == "__main__":
    unittest.main()
