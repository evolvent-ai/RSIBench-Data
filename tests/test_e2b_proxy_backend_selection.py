import unittest
import sys
import types
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.modules.setdefault("e2b", types.SimpleNamespace(AsyncSandbox=object, Template=object))
sys.modules.setdefault("e2b.template", types.SimpleNamespace())
sys.modules.setdefault("e2b.template.logger", types.SimpleNamespace(LogEntry=object))

from backend.e2b_eval.e2b_proxy_manager import (
    PROXY_BACKEND_OAI,
    PROXY_BACKEND_SDK,
    select_proxy_backend,
)
from backend.e2b_eval import tool_proxy
from backend.e2b_eval import __main__ as e2b_main
from backend.e2b_eval.tool_proxy import SdkSamplingBackend, select_backend


class E2BProxyBackendSelectionTest(unittest.TestCase):
    def test_auto_uses_sdk_for_checkpoints_and_base_models(self) -> None:
        self.assertEqual(select_proxy_backend("tinker://checkpoint"), PROXY_BACKEND_SDK)
        self.assertEqual(select_backend("tinker://checkpoint"), "sdk")
        self.assertEqual(select_proxy_backend("openai/tinker://checkpoint"), PROXY_BACKEND_SDK)
        self.assertEqual(select_backend("openai/tinker://checkpoint"), "sdk")
        self.assertEqual(select_proxy_backend("Qwen/Qwen3.5-35B-A3B-Base"), PROXY_BACKEND_SDK)
        self.assertEqual(select_backend("Qwen/Qwen3.5-35B-A3B-Base"), "sdk")

    def test_explicit_oai_override_is_preserved(self) -> None:
        self.assertEqual(select_proxy_backend("tinker://checkpoint", PROXY_BACKEND_OAI), PROXY_BACKEND_OAI)
        self.assertEqual(select_backend("tinker://checkpoint", "oai"), "oai")

    def test_fireworks_sampler_reconnects_to_training_session(self) -> None:
        # Import before patching sys.modules so mock cleanup does not unload
        # tinker (and its native numpy dependency) from the test process.
        __import__("tinker")
        tokenizer = object()
        sampling_client = object()
        service_client = Mock()
        service_client.create_sampling_client.return_value = sampling_client
        constructor = Mock(return_value=service_client)
        auto_tokenizer = Mock()
        auto_tokenizer.from_pretrained.return_value = tokenizer
        sdk_module = types.ModuleType("fireworks.training.sdk")
        sdk_module.FiretitanServiceClient = constructor
        transformers_module = types.ModuleType("transformers")
        transformers_module.AutoTokenizer = auto_tokenizer

        with patch.dict(
            sys.modules,
            {
                "fireworks.training.sdk": sdk_module,
                "transformers": transformers_module,
            },
        ), patch.multiple(
            tool_proxy,
            FIREWORKS_KEY="fw_test",
            TRAINING_SESSION_ID="session-123",
            TOKENIZER_MODEL="Qwen/test-tokenizer",
            FIREWORKS_SERVERLESS_BASE_URL="https://example.test/serverless",
        ):
            backend = SdkSamplingBackend("tinker://sampler/checkpoint", training_backend="fireworks")

        self.assertIs(backend.sampling_client, sampling_client)
        constructor.assert_called_once_with(
            api_key="fw_test",
            base_url="https://example.test/serverless",
            session_id="session-123",
            user_metadata={"purpose": "rsibench-data-e2b-proxy"},
        )
        service_client.create_sampling_client.assert_called_once_with(
            model_path="tinker://sampler/checkpoint",
            tokenizer=tokenizer,
        )

    def test_fireworks_eval_validates_pricing_before_remote_work(self) -> None:
        args = types.SimpleNamespace(
            training_backend="fireworks",
            base_model="Qwen/Qwen3.5-9B",
        )

        with patch.object(
            e2b_main.argparse.ArgumentParser,
            "parse_args",
            return_value=args,
        ), patch.dict(
            "os.environ",
            {"FIREWORKS_API_KEY": "fw_test", "E2B_API_KEY": "e2b_test"},
            clear=True,
        ), patch.object(
            e2b_main,
            "price_per_1m",
            side_effect=ValueError("missing Fireworks sampling rate"),
        ), patch.object(
            e2b_main.asyncio,
            "run",
        ) as run_eval:
            with self.assertRaisesRegex(ValueError, "missing Fireworks sampling rate"):
                e2b_main.main()

        run_eval.assert_not_called()


if __name__ == "__main__":
    unittest.main()
