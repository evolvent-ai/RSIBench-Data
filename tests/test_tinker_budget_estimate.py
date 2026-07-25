from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


def _load_script_module(name: str, relative_path: str):
    path = Path(__file__).resolve().parents[1] / relative_path
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class FakeTokenizer:
    eos_token = "<eos>"

    def apply_chat_template(self, messages, *, tokenize=False, add_generation_prompt=False):
        assert not tokenize
        text = "\n".join(f"{message['role']}:{message['content']}" for message in messages)
        if add_generation_prompt:
            text += "\nassistant:"
        return text

    def encode(self, text, add_special_tokens=False):
        return [ord(char) % 257 for char in text]


class TinkerBudgetEstimateTest(unittest.TestCase):
    def test_default_qwen36_pricing_and_env_override(self) -> None:
        pricing = _load_script_module("tinker_pricing_test", "backend/tinker/pricing.py")

        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(pricing.price_per_1m("Qwen/Qwen3.6-35B-A3B", "prefill"), 0.36)
            self.assertEqual(pricing.price_per_1m("Qwen/Qwen3.6-35B-A3B", "sample"), 0.89)
            self.assertEqual(pricing.price_per_1m("Qwen/Qwen3.6-35B-A3B", "train"), 1.07)

        with patch.dict("os.environ", {"TINKER_TRAIN_USD_PER_1M_TOKENS": "2.5"}, clear=True):
            self.assertEqual(pricing.price_per_1m("Qwen/Qwen3.6-35B-A3B", "train"), 2.5)

    def test_estimate_attempt_cost_uses_scheduled_training_tokens(self) -> None:
        estimator = _load_script_module(
            "estimate_attempt_cost_test",
            "backend/tinker/estimate_attempt_cost.py",
        )
        config = dict(estimator.DEFAULTS)
        config.update(
            {
                "train_max_steps": 2,
                "train_batch_size": 1,
                "train_gradient_accumulation_steps": 1,
                "train_max_length": 4096,
            }
        )
        records = [
            {
                "messages": [
                    {"role": "user", "content": "fix parser"},
                    {"role": "assistant", "content": "add a regression test"},
                ]
            },
            {
                "messages": [
                    {"role": "user", "content": "fix cache"},
                    {"role": "assistant", "content": "invalidate stale entries"},
                ]
            },
        ]

        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "train_messages.jsonl"
            path.write_text(
                "".join(json.dumps(record) + "\n" for record in records),
                encoding="utf-8",
            )
            with patch.object(estimator, "get_tokenizer", return_value=FakeTokenizer()):
                with patch.dict("os.environ", {}, clear=True):
                    estimate = estimator.estimate_attempt_cost(
                        model="Qwen/Qwen3.6-35B-A3B",
                        train_data=path,
                        config=config,
                    )

        expected_tokens = sum(item["total_tokens"] for item in estimate["unique_example_tokens"])
        self.assertEqual(estimate["scheduled_training_examples"], 2)
        self.assertEqual(estimate["estimated_train_tokens"], expected_tokens)
        self.assertAlmostEqual(
            estimate["estimated_train_usd"],
            expected_tokens / 1_000_000 * 1.07,
        )

    def test_tinker_datum_shapes_match_cross_entropy_contract(self) -> None:
        trainer = _load_script_module("train_lora_sft_test", "backend/tinker/train_lora_sft.py")
        records = [
            {
                "messages": [
                    {"role": "system", "content": "act as a swe agent"},
                    {"role": "user", "content": "fix parser"},
                    {"role": "assistant", "content": "add a regression test"},
                ]
            }
        ]

        examples, skipped = trainer.build_tinker_data(
            records,
            FakeTokenizer(),
            max_length=4096,
            train_on_all_assistant=False,
        )

        self.assertFalse(skipped)
        self.assertEqual(len(examples), 1)
        example = examples[0]
        datum = example["datum"]
        self.assertEqual(datum.model_input.length, example["sequence_tokens"])
        self.assertEqual(datum.loss_fn_inputs["target_tokens"].shape, [example["sequence_tokens"]])
        self.assertEqual(datum.loss_fn_inputs["weights"].shape, [example["sequence_tokens"]])
        self.assertGreater(example["trainable_tokens"], 0)
        self.assertLess(example["trainable_tokens"], example["sequence_tokens"])


if __name__ == "__main__":
    unittest.main()
