from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock


def _load_env_loader():
    path = Path(__file__).resolve().parents[1] / "runner" / "lib" / "env_loader.py"
    spec = importlib.util.spec_from_file_location("env_loader", path)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class EnvLoaderTest(unittest.TestCase):
    def setUp(self) -> None:
        self.module = _load_env_loader()

    def test_load_repo_env_reads_repository_root_env(self) -> None:
        expected = Path(__file__).resolve().parents[1] / ".env"

        with mock.patch.object(self.module, "load_env_file") as load_env_file:
            self.module.load_repo_env(override=True)

        load_env_file.assert_called_once_with(expected, override=True)

    def test_load_env_file_does_not_override_existing_by_default(self) -> None:
        with mock.patch.dict(os.environ, {"DGB_TEST_KEY": "existing"}, clear=False):
            with tempfile.TemporaryDirectory() as tmp:
                env_file = Path(tmp) / ".env"
                env_file.write_text("DGB_TEST_KEY=new\n", encoding="utf-8")
                self.module.load_env_file(env_file)
                self.assertEqual(os.environ["DGB_TEST_KEY"], "existing")


if __name__ == "__main__":
    unittest.main()
