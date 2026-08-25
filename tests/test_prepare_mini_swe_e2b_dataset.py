from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.prepare_mini_swe_e2b_dataset import MARKER, main


class PrepareMiniSweE2BDatasetTest(unittest.TestCase):
    def test_main_copies_dataset_and_appends_preinstall_layer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            dockerfile = source / "task" / "environment" / "Dockerfile"
            dockerfile.parent.mkdir(parents=True)
            dockerfile.write_text("FROM ubuntu:24.04\n", encoding="utf-8")
            (source / "task" / "task.toml").write_text("version = '1'\n", encoding="utf-8")
            output = root / "output"

            with patch(
                "sys.argv", ["prepare", "--source", str(source), "--output", str(output)]
            ):
                self.assertEqual(main(), 0)

            result = (output / "task" / "environment" / "Dockerfile").read_text(
                encoding="utf-8"
            )
            self.assertIn(MARKER, result)
            self.assertIn("mini-swe-agent==2.4.5", result)
            self.assertTrue((output / "task" / "task.toml").is_file())


if __name__ == "__main__":
    unittest.main()
