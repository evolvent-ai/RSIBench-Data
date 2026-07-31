import unittest
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.modules.setdefault("e2b", types.SimpleNamespace(AsyncSandbox=object, Template=object))
sys.modules.setdefault("e2b.template", types.SimpleNamespace())
sys.modules.setdefault("e2b.template.logger", types.SimpleNamespace(LogEntry=object))

from backend.e2b_eval.e2b_proxy_manager import (
    PROXY_BACKEND_OAI,
    PROXY_BACKEND_SDK,
    select_proxy_backend,
)
from backend.e2b_eval.tool_proxy import select_backend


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


if __name__ == "__main__":
    unittest.main()
