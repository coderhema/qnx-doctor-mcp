"""Report generation tests using SIMULATED QNX output only."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from qnx_doctor import SCHEMA_VERSION
from qnx_doctor.ai import local_explanation
from qnx_doctor.analyzer import analyze
from qnx_doctor.config import Config
from qnx_doctor.evidence import create_bundle, write_report, write_transcript
from qnx_doctor.models import AIResult, BuildTestResult
from qnx_doctor.parsers import build_snapshot

FIXTURES = Path(__file__).parent / "fixtures" / "simulated_qnx8"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class ReportTests(unittest.TestCase):
    def test_report_is_json_and_labeled_simulated(self) -> None:
        config = Config()
        config.ssh.host = "simulated.invalid"
        snapshot = build_snapshot(
            uname=fixture("uname.stdout.txt"),
            pidin=fixture("pidin.stdout.txt"),
            pidin_mem=fixture("pidin_mem.stdout.txt"),
            df=fixture("df.stdout.txt"),
            slog2info=fixture("slog2info.stdout.txt"),
        )
        findings = analyze(snapshot, config.thresholds)
        with tempfile.TemporaryDirectory() as tmp:
            bundle = create_bundle(config, root=Path(tmp), simulated=True)
            report_path = write_report(
                bundle,
                config=config,
                snapshot=snapshot,
                findings=findings,
                command_results=[],
                build_result=BuildTestResult(attempted=False),
                ai_result=AIResult(enabled=False),
                local_summary=local_explanation(findings),
                exit_code=2,
                errors=[],
            )
            data = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(data["schema_version"], SCHEMA_VERSION)
            self.assertTrue(data["simulated_evidence"])
            self.assertIn("NOT captured", data["notice"])
            self.assertIn("qnx-version", {f["id"] for f in data["findings"]})
            self.assertFalse(data["safety"]["auto_execute_fixes"])
            self.assertIn("QNX", data["target"]["qnx_version_reported"])
            # No API key material may be serialized.
            self.assertNotIn("sk-abcdefghijklmnop123456", report_path.read_text(encoding="utf-8"))

    def test_transcript_redacts_api_key_like_text(self) -> None:
        config = Config()
        with tempfile.TemporaryDirectory() as tmp:
            bundle = create_bundle(config, root=Path(tmp), simulated=True)
            path = write_transcript(
                bundle,
                ["normal line", "Authorization: Bearer sk-abcdefghijklmnop123456"],
            )
            text = path.read_text(encoding="utf-8")
            self.assertIn("normal line", text)
            self.assertNotIn("sk-abcdefghijklmnop123456", text)
            self.assertIn("[REDACTED]", text)

    def test_evidence_directories_are_timestamped_and_unique(self) -> None:
        config = Config()
        with tempfile.TemporaryDirectory() as tmp:
            first = create_bundle(config, root=Path(tmp), simulated=True)
            second = create_bundle(config, root=Path(tmp), simulated=True)
            self.assertNotEqual(first.directory, second.directory)
            self.assertTrue(first.raw_directory.is_dir())
            self.assertTrue(first.directory.name.endswith("-simulated"))