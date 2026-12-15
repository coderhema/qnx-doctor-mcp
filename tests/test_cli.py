"""CLI smoke tests using the SIMULATED fixture."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from qnx_doctor.cli import main

FIXTURES = Path(__file__).parent / "fixtures" / "simulated_qnx8"


class CLITests(unittest.TestCase):
    def test_simulate_writes_labeled_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code = main(
                [
                    "simulate",
                    "--fixture",
                    str(FIXTURES),
                    "--output-dir",
                    tmp,
                ]
            )
            self.assertIn(code, (0, 1, 2))
            runs = list(Path(tmp).iterdir())
            self.assertEqual(len(runs), 1)
            report = json.loads((runs[0] / "report.json").read_text(encoding="utf-8"))
            self.assertTrue(report["simulated_evidence"])
            self.assertIn("NOT captured", report["notice"])
            self.assertTrue((runs[0] / "raw" / "pidin.stdout.txt").is_file())
            self.assertTrue((runs[0] / "run.log").is_file())

    def test_init_config_then_analyze_simulated_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "qnx-doctor.toml"
            self.assertEqual(main(["init-config", "--path", str(config_path)]), 0)
            self.assertTrue(config_path.is_file())

            out = Path(tmp) / "runs"
            main(["simulate", "--fixture", str(FIXTURES), "--output-dir", str(out)])
            run_dir = next(out.iterdir())
            analysis_path = Path(tmp) / "analysis.json"
            code = main(
                [
                    "analyze",
                    "--run-dir",
                    str(run_dir),
                    "--output",
                    str(analysis_path),
                ]
            )
            self.assertIn(code, (0, 1, 2))
            data = json.loads(analysis_path.read_text(encoding="utf-8"))
            self.assertIn("findings", data)
            self.assertTrue(data["simulated_evidence"])

    def test_missing_fixture_is_an_error(self) -> None:
        self.assertEqual(
            main(["simulate", "--fixture", "does-not-exist", "--output-dir", "."]),
            3,
        )