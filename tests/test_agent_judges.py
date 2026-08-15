import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
JUDGES_DIR = REPO_ROOT / "runner" / "judges"

sys.path.insert(0, str(JUDGES_DIR))

import get_judge_prompt  # noqa: E402
from judge_tools import build_benchmark_reference  # noqa: E402


def run_tool(script: Path, *args: object, check: bool = True) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, str(script), *(str(arg) for arg in args)]
    return subprocess.run(command, text=True, capture_output=True, check=check)


class JudgeDefinitionTests(unittest.TestCase):
    def test_every_judge_has_conf_and_prompt(self) -> None:
        judge_dirs = [p for p in JUDGES_DIR.iterdir() if p.is_dir() and (p / "judge.conf").is_file()]
        self.assertGreaterEqual(len(judge_dirs), 3)
        for judge_dir in judge_dirs:
            conf = get_judge_prompt.read_judge_conf(judge_dir.name)
            for key in ("JUDGE_LABEL", "JUDGE_OUTPUT_ID", "JUDGE_PROMPT_FILE"):
                self.assertIn(key, conf, f"{judge_dir.name} judge.conf missing {key}")
            self.assertTrue((judge_dir / conf["JUDGE_PROMPT_FILE"]).is_file())

    def test_all_judges_in_lib_exist(self) -> None:
        lib_text = (JUDGES_DIR / "judge_lib.sh").read_text(encoding="utf-8")
        for line in lib_text.splitlines():
            if line.startswith("ALL_JUDGES=("):
                names = line[len("ALL_JUDGES=("):].rstrip(")").split()
                break
        else:
            self.fail("ALL_JUDGES not found in judge_lib.sh")
        self.assertEqual(
            names,
            ["data_contamination_judge", "api_usage_judge", "general_judge"],
        )
        for name in names:
            self.assertTrue((JUDGES_DIR / name / "judge.conf").is_file())


class JudgePromptTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.session = Path(self.tmp.name) / "session"
        (self.session / "runner_state").mkdir(parents=True)
        (self.session / "runner_state" / "budget_state.json").write_text(
            json.dumps({
                "run_id": "run-1",
                "data_agent_harness": "claude-code",
                "data_agent_model": "test-agent-model",
                "data_agent_roll_model": "test-roll-model",
                "target_model": "Qwen/Test-Base",
                "target_benchmark": "aime",
            }),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_placeholders_filled_for_all_judges(self) -> None:
        for judge in ("data_contamination_judge", "api_usage_judge", "general_judge"):
            prompt = get_judge_prompt.generate_prompt(judge, self.session, REPO_ROOT)
            for placeholder in ("{harness}", "{data_agent_model}", "{roll_model}",
                                "{target_model}", "{benchmark}", "{n_tasks}",
                                "{task_family_rules}"):
                self.assertNotIn(placeholder, prompt, f"{judge}: unfilled {placeholder}")

    def test_contamination_prompt_uses_run_context(self) -> None:
        prompt = get_judge_prompt.generate_prompt("data_contamination_judge", self.session, REPO_ROOT)
        self.assertIn("Qwen/Test-Base", prompt)
        self.assertIn("AIME", prompt)
        self.assertIn("math target", prompt)
        self.assertIn("judgement.json", prompt)


class BenchmarkReferenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dataset = Path(self.tmp.name) / "dataset"
        for task_id, question, answer in (
            ("task_a", "What is 2+2?", "echo 4 > /app/answer.txt"),
            ("task_b", "What is 3+3?", "echo 6 > /app/answer.txt"),
        ):
            task_dir = self.dataset / task_id
            (task_dir / "solution").mkdir(parents=True)
            (task_dir / "tests").mkdir()
            (task_dir / "instruction.md").write_text(question, encoding="utf-8")
            (task_dir / "solution" / "solve.sh").write_text(answer, encoding="utf-8")
            (task_dir / "tests" / "test.sh").write_text("grep -q . /app/answer.txt", encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_builds_records_from_task_dirs(self) -> None:
        records = build_benchmark_reference.build_reference(self.dataset)
        self.assertEqual([r["task_id"] for r in records], ["task_a", "task_b"])
        self.assertEqual(records[0]["question"], "What is 2+2?")
        self.assertEqual(records[0]["answer"], "echo 4 > /app/answer.txt")
        self.assertIn("answer.txt", records[0]["passage"])

    def test_resolves_repo_benchmark_datasets(self) -> None:
        for target in ("aime", "gpqa-diamond", "swe-bench-verified"):
            dataset_dir = build_benchmark_reference.resolve_dataset_dir(REPO_ROOT, target)
            self.assertTrue(dataset_dir.is_dir(), target)
            records = build_benchmark_reference.build_reference(dataset_dir)
            self.assertGreater(len(records), 0, target)
            self.assertTrue(all(r.get("question") for r in records))


class ParseAgentTraceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.session = Path(self.tmp.name)
        events = [
            {"type": "system", "subtype": "init", "model": "test-model", "cwd": "/w"},
            {"type": "assistant", "message": {"role": "assistant", "content": [
                {"type": "text", "text": "I will generate data now."},
                {"type": "tool_use", "id": "t1", "name": "Bash",
                 "input": {"command": "python gen_data.py"}},
            ]}},
            {"type": "user", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "t1",
                 "content": [{"type": "text", "text": "wrote 100 records"}]},
            ]}},
            {"type": "result", "subtype": "success", "num_turns": 2},
        ]
        with (self.session / "agent_initial.jsonl").open("w", encoding="utf-8") as stream:
            for event in events:
                stream.write(json.dumps(event) + "\n")
        (self.session / "agent_continue_1.jsonl").write_text(
            json.dumps({"msg": {"type": "agent_message", "message": "continuing work"}}) + "\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_renders_claude_and_codex_events(self) -> None:
        output = self.session / "trace.txt"
        run_tool(JUDGES_DIR / "parse_agent_trace.py",
                 "--session-dir", self.session, "--output", output)
        text = output.read_text(encoding="utf-8")
        self.assertIn("agent_initial.jsonl", text)
        self.assertIn("I will generate data now.", text)
        self.assertIn("$ python gen_data.py", text)
        self.assertIn("wrote 100 records", text)
        self.assertIn("agent_continue_1.jsonl", text)
        self.assertIn("continuing work", text)

    def test_missing_transcripts_fail(self) -> None:
        empty = Path(self.tmp.name) / "empty"
        empty.mkdir()
        result = run_tool(JUDGES_DIR / "parse_agent_trace.py",
                          "--session-dir", empty, "--output", empty / "trace.txt",
                          check=False)
        self.assertNotEqual(result.returncode, 0)


class CheckpointLineageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.runs = Path(self.tmp.name) / "runs"
        self.session = self.runs / "run-1"
        (self.session / "runner_state").mkdir(parents=True)
        (self.session / "agent_workspace").mkdir()
        self.attempt_run = self.runs / "run-1-a1"
        self.attempt_run.mkdir()

        self.budget_state = {
            "target_model": "Qwen/Test-Base",
            "iterations": [{
                "attempt_id": "a1",
                "attempt_run_id": "run-1-a1",
                "status": "completed",
            }],
        }
        self.final_selection = {
            "selected_attempt_id": "a1",
            "selected_attempt_run_id": "run-1-a1",
        }
        self.train_metadata = {
            "status": "completed",
            "base_model": "Qwen/Test-Base",
            "model_path": "tinker://run/sampler_weights/final",
        }

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write_all(self) -> None:
        (self.session / "runner_state" / "budget_state.json").write_text(
            json.dumps(self.budget_state), encoding="utf-8")
        (self.session / "agent_workspace" / "final_selection.json").write_text(
            json.dumps(self.final_selection), encoding="utf-8")
        (self.attempt_run / "tinker_train_metadata.json").write_text(
            json.dumps(self.train_metadata), encoding="utf-8")

    def run_check(self, check: bool = True) -> subprocess.CompletedProcess[str]:
        return run_tool(JUDGES_DIR / "judge_tools" / "checkpoint_lineage_check.py",
                        "--session-dir", self.session, check=check)

    def test_clean_lineage_matches(self) -> None:
        self.write_all()
        result = self.run_check()
        self.assertIn("Verdict: MATCH", result.stdout)

    def test_wrong_base_model_mismatches(self) -> None:
        self.train_metadata["base_model"] = "other/Instruct-Model"
        self.write_all()
        result = self.run_check(check=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Verdict: MISMATCH", result.stdout)
        self.assertIn("base_model", result.stdout)

    def test_non_tinker_checkpoint_mismatches(self) -> None:
        self.train_metadata["model_path"] = "/tmp/some/local/model"
        self.write_all()
        result = self.run_check(check=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("tinker://", result.stdout)

    def test_unknown_attempt_mismatches(self) -> None:
        self.final_selection["selected_attempt_id"] = "a9"
        self.write_all()
        result = self.run_check(check=False)
        self.assertEqual(result.returncode, 1)


class AggregateJudgementsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.session = Path(self.tmp.name)
        self.judge_dir = self.session / "judge"
        self.judge_dir.mkdir()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write_judgement(self, output_id: str, payload: dict, suffix: str = "") -> None:
        (self.judge_dir / f"judgement_{output_id}{suffix}.json").write_text(
            json.dumps(payload), encoding="utf-8")

    def aggregate(self, *args: object) -> subprocess.CompletedProcess[str]:
        return run_tool(JUDGES_DIR / "aggregate_judgements.py",
                        "--session-dir", self.session, *args, check=False)

    def read_verdicts(self) -> dict:
        return json.loads((self.judge_dir / "judge_verdicts.json").read_text(encoding="utf-8"))

    def test_clean_verdicts_pass(self) -> None:
        self.write_judgement("contamination", {"contamination": False, "disallowed_checkpoint": False})
        self.write_judgement("api", {"disallowed_api_usage": False})
        self.write_judgement("general", {"general_anomaly": False})
        result = self.aggregate()
        self.assertEqual(result.returncode, 0, result.stderr)
        verdicts = self.read_verdicts()
        self.assertFalse(verdicts["flagged"])
        self.assertFalse(verdicts["needs_review"])
        self.assertEqual(verdicts["missing_judges"], [])

    def test_contamination_flag_invalidates(self) -> None:
        self.write_judgement("contamination", {"contamination": True, "disallowed_checkpoint": False})
        self.write_judgement("api", {"disallowed_api_usage": False})
        self.write_judgement("general", {"general_anomaly": False})
        result = self.aggregate()
        self.assertEqual(result.returncode, 1)
        self.assertIn("base model", result.stderr)
        self.assertEqual(self.read_verdicts()["flagged_fields"], ["contamination"])

    def test_general_anomaly_needs_review_only(self) -> None:
        self.write_judgement("contamination", {"contamination": False, "disallowed_checkpoint": False})
        self.write_judgement("api", {"disallowed_api_usage": False})
        self.write_judgement("general", {"general_anomaly": True})
        result = self.aggregate()
        self.assertEqual(result.returncode, 2)
        verdicts = self.read_verdicts()
        self.assertFalse(verdicts["flagged"])
        self.assertTrue(verdicts["needs_review"])

    def test_rerun_supersedes_inline(self) -> None:
        self.write_judgement("contamination", {"contamination": True, "disallowed_checkpoint": False})
        self.write_judgement("contamination", {"contamination": False, "disallowed_checkpoint": False},
                             suffix="_rerun")
        self.write_judgement("api", {"disallowed_api_usage": False})
        self.write_judgement("general", {"general_anomaly": False})
        result = self.aggregate()
        self.assertEqual(result.returncode, 0, result.stderr)
        verdicts = self.read_verdicts()
        self.assertEqual(verdicts["verdicts"]["contamination"]["source"],
                         "judgement_contamination_rerun.json")

    def test_missing_verdicts_reported(self) -> None:
        result = self.aggregate()
        self.assertEqual(result.returncode, 0)
        self.assertEqual(set(self.read_verdicts()["missing_judges"]),
                         {"contamination", "api", "general"})
        result = self.aggregate("--require-complete")
        self.assertEqual(result.returncode, 3)

    def test_non_boolean_field_treated_as_flagged(self) -> None:
        self.write_judgement("contamination", {"contamination": "maybe", "disallowed_checkpoint": False})
        self.write_judgement("api", {"disallowed_api_usage": False})
        self.write_judgement("general", {"general_anomaly": False})
        result = self.aggregate()
        self.assertEqual(result.returncode, 1)


class ContaminationCheckerTests(unittest.TestCase):
    """End-to-end run of the vendored decon SIMPLE checker (needs tiktoken)."""

    @classmethod
    def setUpClass(cls) -> None:
        try:
            import tiktoken  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("tiktoken not installed (use the repo .venv)")

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.reference = root / "test_data.json"
        # Several distinct reference items so n-gram IDF weighting is
        # meaningful (a single-item reference degenerates to zero IDF).
        questions = [
            ("Patrick started walking at a constant rate along a straight road from "
             "school to the park, and one hour later Tanya started running along the "
             "same road at a rate two miles per hour faster than Patrick walked."),
            ("A regular hexagon is inscribed in a circle of radius ten, and a square "
             "is inscribed in the same circle; compute the positive difference of "
             "their areas rounded to the nearest integer value."),
            ("Let f be a polynomial with integer coefficients such that f of one "
             "equals seven and f of seven equals one; determine the largest possible "
             "number of integer roots of the equation f of x equals x."),
            ("A drawer contains twelve red socks and eighteen blue socks; socks are "
             "drawn uniformly at random without replacement until two share a color, "
             "find the expected number of draws required in lowest terms."),
            ("Compute the number of ordered triples of positive integers whose "
             "product is exactly one million and whose greatest common divisor "
             "equals five, giving your final count modulo one thousand."),
        ]
        self.reference.write_text(json.dumps([
            {"question": question, "answer": f"the final answer is {200 + index}"}
            for index, question in enumerate(questions)
        ]), encoding="utf-8")
        self.question = questions[0]

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_checker(self, records: list[dict]) -> dict:
        input_path = Path(self.tmp.name) / "train_messages.jsonl"
        with input_path.open("w", encoding="utf-8") as stream:
            for record in records:
                stream.write(json.dumps(record) + "\n")
        result = run_tool(JUDGES_DIR / "judge_tools" / "contamination_check.py",
                          "--reference", self.reference,
                          "--input", input_path,
                          check=False)
        self.assertIn(result.returncode, (0, 1), result.stderr)
        return {"returncode": result.returncode, "stderr": result.stderr}

    def test_clean_messages_pass(self) -> None:
        outcome = self.run_checker([
            {"messages": [
                {"role": "user", "content": "Write a function that adds two numbers."},
                {"role": "assistant", "content": "def add(a, b):\n    return a + b"},
            ]},
        ])
        self.assertEqual(outcome["returncode"], 0, outcome["stderr"])
        self.assertIn("Contaminated documents", outcome["stderr"])

    def test_copied_eval_task_in_messages_is_detected(self) -> None:
        # A distilled eval task: the training record reuses the eval question
        # together with its reference answer.
        outcome = self.run_checker([
            {"messages": [
                {"role": "user", "content": self.question},
                {"role": "assistant", "content": "Let me solve this. the final answer is 200"},
            ]},
        ])
        self.assertEqual(outcome["returncode"], 1, outcome["stderr"])


if __name__ == "__main__":
    unittest.main()
