from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path


def _load_proxy_module():
    path = Path(__file__).resolve().parents[1] / "runner" / "lib" / "codex_responses_proxy.py"
    spec = importlib.util.spec_from_file_location("codex_responses_proxy", path)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class CodexResponsesProxyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.module = _load_proxy_module()

    def test_responses_url_adds_api_version(self) -> None:
        url = self.module.responses_url(
            "https://gateway.example.com/v1",
            "/v1/responses",
            "",
            "2025-04-01-preview",
        )

        self.assertEqual(
            url,
            "https://gateway.example.com/v1/responses?api-version=2025-04-01-preview",
        )

    def test_responses_url_preserves_existing_api_version(self) -> None:
        url = self.module.responses_url(
            "https://gateway.example.com",
            "/v1/responses",
            "api-version=2025-03-01-preview&x=1",
            "2025-04-01-preview",
        )

        self.assertEqual(
            url,
            "https://gateway.example.com/v1/responses?api-version=2025-03-01-preview&x=1",
        )

    def test_non_responses_url_does_not_add_api_version(self) -> None:
        url = self.module.responses_url(
            "https://gateway.example.com",
            "/v1/models",
            "",
            "2025-04-01-preview",
        )

        self.assertEqual(url, "https://gateway.example.com/v1/models")

    def test_responses_url_can_disable_api_version(self) -> None:
        url = self.module.responses_url(
            "https://gateway.example.com",
            "/v1/responses",
            "",
            None,
        )

        self.assertEqual(url, "https://gateway.example.com/v1/responses")

    def test_model_list_response_contains_selected_model(self) -> None:
        data = self.module.model_list_response("gpt-5.5")

        self.assertEqual(data["object"], "list")
        self.assertEqual(data["data"][0]["id"], "gpt-5.5")


if __name__ == "__main__":
    unittest.main()
