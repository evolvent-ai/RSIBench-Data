from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
import sys
import types
from pathlib import Path
from unittest.mock import Mock, patch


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
    name_or_path = "Qwen/test-tokenizer"

    def apply_chat_template(self, messages, *, tokenize=False, add_generation_prompt=False):
        assert not tokenize
        text = "\n".join(f"{message['role']}:{message['content']}" for message in messages)
        if add_generation_prompt:
            text += "\nassistant:"
        return text

    def encode(self, text, add_special_tokens=False):
        return [ord(char) % 257 for char in text]


class TinkerBudgetEstimateTest(unittest.TestCase):
    def test_fireworks_checkpoint_name_reserves_session_suffix(self) -> None:
        trainer = _load_script_module(
            "fireworks_checkpoint_name_test",
            "backend/tinker/train_lora_sft.py",
        )

        name = trainer.fireworks_checkpoint_name(
            "RSIBench_Data/Very_Long_Run_Name_That_Would_Exceed_The_FireTitan_DNS_Label_Limit"
        )

        self.assertLessEqual(len(name), 54)
        self.assertRegex(name, r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")
        self.assertLessEqual(len(f"{name}-deadbeef"), 63)

    def test_default_qwen36_pricing_and_env_override(self) -> None:
        pricing = _load_script_module("tinker_pricing_test", "backend/tinker/pricing.py")

        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(pricing.price_per_1m("Qwen/Qwen3.6-35B-A3B", "prefill"), 0.36)
            self.assertEqual(pricing.price_per_1m("Qwen/Qwen3.6-35B-A3B", "sample"), 0.89)
            self.assertEqual(pricing.price_per_1m("Qwen/Qwen3.6-35B-A3B", "train"), 1.07)

        with patch.dict("os.environ", {"TINKER_TRAIN_USD_PER_1M_TOKENS": "2.5"}, clear=True):
            self.assertEqual(pricing.price_per_1m("Qwen/Qwen3.6-35B-A3B", "train"), 2.5)

    def test_fireworks_pricing_requires_explicit_account_rates(self) -> None:
        pricing = _load_script_module("fireworks_pricing_test", "backend/tinker/pricing.py")

        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(ValueError, "FIREWORKS_SERVERLESS_TRAIN_USD_PER_1M"):
                pricing.price_per_1m(
                    "Qwen/Qwen3.6-35B-A3B",
                    "train",
                    backend="fireworks",
                )

        env = {
            "FIREWORKS_SERVERLESS_PREFILL_USD_PER_1M": "0.1",
            "FIREWORKS_SERVERLESS_SAMPLE_USD_PER_1M": "0.2",
            "FIREWORKS_SERVERLESS_TRAIN_USD_PER_1M": "0.3",
        }
        with patch.dict("os.environ", env, clear=True):
            self.assertEqual(
                pricing.price_per_1m("Qwen/Qwen3.6-35B-A3B", "train", backend="fireworks"),
                0.3,
            )

    def test_fireworks_service_client_uses_serverless_endpoint(self) -> None:
        trainer = _load_script_module("fireworks_trainer_client_test", "backend/tinker/train_lora_sft.py")
        client = object()
        constructor = Mock(return_value=client)
        fireworks_module = types.ModuleType("fireworks")
        training_module = types.ModuleType("fireworks.training")
        sdk_module = types.ModuleType("fireworks.training.sdk")
        sdk_module.FiretitanServiceClient = constructor

        with patch.dict(
            sys.modules,
            {
                "fireworks": fireworks_module,
                "fireworks.training": training_module,
                "fireworks.training.sdk": sdk_module,
            },
        ):
            result = trainer.create_service_client(
                backend="fireworks",
                api_key="fw_test",
                base_url="https://example.test/training/v1/serverless",
                user_metadata={"purpose": "test"},
            )

        self.assertIs(result, client)
        constructor.assert_called_once_with(
            api_key="fw_test",
            base_url="https://example.test/training/v1/serverless",
            user_metadata={"purpose": "test"},
        )

    def test_fireworks_training_validates_pricing_before_remote_session(self) -> None:
        trainer = _load_script_module(
            "fireworks_training_pricing_preflight_test",
            "backend/tinker/train_lora_sft.py",
        )
        args = types.SimpleNamespace(
            run_id="fw-pricing-preflight",
            model="Qwen/Qwen3.5-9B",
            training_model="accounts/fireworks/models/qwen3p5-9b",
            tokenizer_model="Qwen/Qwen3.5-9B",
            training_backend="fireworks",
            training_base_url="https://example.test/serverless",
            train_data="unused.jsonl",
            output="unused.json",
            max_steps=1,
            batch_size=1,
            gradient_accumulation_steps=1,
        )

        with patch.object(trainer, "parse_args", return_value=args), patch.object(
            trainer,
            "create_service_client",
        ) as create_service_client, patch.dict(
            "os.environ",
            {"FIREWORKS_API_KEY": "fw_test"},
            clear=True,
        ):
            with self.assertRaisesRegex(
                ValueError,
                "FIREWORKS_SERVERLESS_TRAIN_USD_PER_1M",
            ):
                trainer.main()

        create_service_client.assert_not_called()

    def test_fireworks_training_validates_model_resource_before_remote_session(self) -> None:
        trainer = _load_script_module(
            "fireworks_training_model_preflight_test",
            "backend/tinker/train_lora_sft.py",
        )
        args = types.SimpleNamespace(
            run_id="fw-model-preflight",
            model="Qwen/Qwen3.5-9B",
            training_model="Qwen/Qwen3.5-9B",
            tokenizer_model="Qwen/Qwen3.5-9B",
            training_backend="fireworks",
            training_base_url="https://example.test/serverless",
            train_data="unused.jsonl",
            output="unused.json",
            max_steps=1,
            batch_size=1,
            gradient_accumulation_steps=1,
        )

        with patch.object(trainer, "parse_args", return_value=args), patch.object(
            trainer,
            "create_service_client",
        ) as create_service_client, patch.dict(
            "os.environ",
            {
                "FIREWORKS_API_KEY": "fw_test",
                "FIREWORKS_SERVERLESS_TRAIN_USD_PER_1M": "1.0",
            },
            clear=True,
        ):
            with self.assertRaisesRegex(SystemExit, "accounts/<account>/models/<model>"):
                trainer.main()

        create_service_client.assert_not_called()

    def test_fireworks_training_writes_sampler_session_metadata(self) -> None:
        trainer = _load_script_module("fireworks_training_main_test", "backend/tinker/train_lora_sft.py")

        class Future:
            def __init__(self, value):
                self.value = value

            def result(self):
                return self.value

        training_client = Mock()
        training_client.get_tokenizer.return_value = FakeTokenizer()
        training_client.forward_backward.return_value = Future(
            types.SimpleNamespace(loss=1.0, metrics={"loss": 1.0})
        )
        training_client.optim_step.return_value = Future(types.SimpleNamespace(metrics={}))
        training_client.save_weights_for_sampler.return_value = Future(
            types.SimpleNamespace(path="tinker://sampler/checkpoint")
        )
        service_client = Mock(training_session_id="ts-test-session")
        service_client.create_lora_training_client.return_value = training_client

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp = Path(tmp_dir)
            train_data = tmp / "train.jsonl"
            output = tmp / "training_metadata.json"
            train_data.write_text(
                json.dumps(
                    {
                        "messages": [
                            {"role": "user", "content": "fix parser"},
                            {"role": "assistant", "content": "add a test"},
                        ]
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            args = types.SimpleNamespace(
                run_id="fw-smoke",
                model="Qwen/Qwen3.5-9B",
                training_model="accounts/fireworks/models/qwen3p5-9b",
                tokenizer_model="Qwen/Qwen3.5-9B",
                training_backend="fireworks",
                training_base_url="https://example.test/serverless",
                train_data=str(train_data),
                output=str(output),
                max_steps=1,
                max_length=4096,
                batch_size=1,
                gradient_accumulation_steps=1,
                learning_rate=1e-4,
                weight_decay=0.0,
                grad_clip_norm=0.0,
                lora_rank=8,
                seed=0,
                max_records=0,
                train_on_all_assistant=False,
                save_name="fw-smoke",
                save_ttl_seconds=0,
            )
            rate_env = {
                "FIREWORKS_API_KEY": "fw_test",
                "FIREWORKS_SERVERLESS_TRAIN_USD_PER_1M": "1.0",
            }
            with patch.object(trainer, "parse_args", return_value=args), patch.object(
                trainer,
                "create_service_client",
                return_value=service_client,
            ), patch.object(
                trainer.AutoTokenizer,
                "from_pretrained",
                return_value=FakeTokenizer(),
            ) as tokenizer_loader, patch.dict(
                "os.environ", rate_env, clear=True
            ), patch(
                "builtins.print"
            ):
                self.assertEqual(trainer.main(), 0)

            metadata = json.loads(output.read_text(encoding="utf-8"))

        service_client.create_lora_training_client.assert_called_once_with(
            base_model="accounts/fireworks/models/qwen3p5-9b",
            rank=8,
            seed=0,
        )
        tokenizer_loader.assert_called_once_with(
            "Qwen/Qwen3.5-9B",
            trust_remote_code=True,
        )
        training_client.save_weights_for_sampler.assert_called_once_with(
            "fw-smoke",
            ttl_seconds=None,
        )
        self.assertEqual(metadata["training_backend"], "fireworks")
        self.assertEqual(metadata["base_model"], "Qwen/Qwen3.5-9B")
        self.assertEqual(metadata["training_model"], "accounts/fireworks/models/qwen3p5-9b")
        self.assertEqual(metadata["model_path"], "tinker://sampler/checkpoint")
        self.assertEqual(metadata["training_session_id"], "ts-test-session")
        self.assertEqual(metadata["tokenizer_model"], "Qwen/test-tokenizer")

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
        self.assertNotIn("training_backend", estimate)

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
