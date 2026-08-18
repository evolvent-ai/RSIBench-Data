from __future__ import annotations

import unittest
from pathlib import Path


class RunAttemptTaskIdsInterfaceTest(unittest.TestCase):
    def test_generated_run_attempt_supports_optional_task_ids_file(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        run_session = (repo_root / "runner" / "run_session.sh").read_text(encoding="utf-8")
        run_chain = (
            repo_root / "runner" / "workspace_template" / "pipeline" / "run_chain.sh"
        ).read_text(encoding="utf-8")
        official_eval = (repo_root / "runner" / "run_official_eval.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn(
            "run_attempt.sh <attempt_id> [--task-ids-file <json_path>]",
            run_session,
        )
        self.assertIn(r'TASK_IDS_FILE="\$WORK_DIR/\$TASK_IDS_FILE"', run_session)
        self.assertIn(r'export DGB_EVAL_TASK_IDS_FILE="\$TASK_IDS_FILE"', run_session)
        self.assertIn("manage_attempt_state.py\" reserve", run_session)
        self.assertIn("validate_task_ids.py", run_session)
        self.assertIn("DGB_ATTEMPT_OWNER", run_session)
        self.assertIn('EVAL_TASK_ARGS=(--task-ids-file "$DGB_EVAL_TASK_IDS_FILE")', run_chain)
        self.assertIn('"${EVAL_TASK_ARGS[@]}"', run_chain)
        self.assertIn(': "${DGB_INFRA_RETRIES:=0}"', run_chain)
        self.assertIn('--infra-retries "$DGB_INFRA_RETRIES"', run_chain)
        self.assertIn(': "${DGB_INFRA_RETRIES:=0}"', official_eval)
        self.assertIn('--infra-retries "$DGB_INFRA_RETRIES"', official_eval)


if __name__ == "__main__":
    unittest.main()
