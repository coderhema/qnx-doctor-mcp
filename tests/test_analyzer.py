"""Analyzer tests using SIMULATED QNX output only."""

from __future__ import annotations

import unittest
from pathlib import Path

from qnx_doctor.analyzer import analyze, highest_severity, summary_counts
from qnx_doctor.config import Thresholds
from qnx_doctor.models import Severity
from qnx_doctor.parsers import build_snapshot

FIXTURES = Path(__file__).parent / "fixtures" / "simulated_qnx8"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def simulated_snapshot():
    return build_snapshot(
        uname=fixture("uname.stdout.txt"),
        uptime=fixture("uptime.stdout.txt"),
        pidin=fixture("pidin.stdout.txt"),
        pidin_mem=fixture("pidin_mem.stdout.txt"),
        df=fixture("df.stdout.txt"),
        slog2info=fixture("slog2info.stdout.txt"),
    )


class AnalyzerTests(unittest.TestCase):
    def test_simulated_snapshot_flags_crash_and_disk(self) -> None:
        findings = analyze(simulated_snapshot(), Thresholds())
        ids = {f.id for f in findings}
        self.assertIn("log-crash-signals", ids)
        self.assertIn("disk-full:/var", ids)
        self.assertIn("qnx-version", ids)
        self.assertEqual(highest_severity(findings), Severity.CRITICAL)
        counts = summary_counts(findings)
        self.assertGreaterEqual(counts["critical"], 1)

    def test_memory_threshold_uses_simulated_values(self) -> None:
        findings = analyze(simulated_snapshot(), Thresholds(memory_warning_percent=80))
        memory = next(f for f in findings if f.id == "memory-usage")
        self.assertEqual(memory.severity, Severity.WARNING)

    def test_non_qnx_target_is_critical(self) -> None:
        snapshot = build_snapshot(uname="Linux host 6.1.0 x86_64\n")
        findings = analyze(snapshot, Thresholds())
        self.assertTrue(any(f.id == "not-qnx" for f in findings))
        self.assertEqual(highest_severity(findings), Severity.CRITICAL)

    def test_empty_snapshot_does_not_crash(self) -> None:
        findings = analyze(build_snapshot(), Thresholds())
        ids = {f.id for f in findings}
        self.assertIn("version-unknown", ids)
        self.assertIn("processes-unavailable", ids)
        self.assertIn("memory-unavailable", ids)

    def test_suggestions_are_advisory_not_commands(self) -> None:
        findings = analyze(simulated_snapshot(), Thresholds())
        for finding in findings:
            self.assertNotIn("rm -rf", finding.suggestion)
            self.assertNotIn("kill -9", finding.suggestion)
            self.assertTrue(finding.suggestion.strip())

    def test_healthy_memory_is_info(self) -> None:
        snapshot = build_snapshot(
            uname="QNX host 8.0.0 x86_64",
            pidin="1 /proc/boot/procnto\n",
            pidin_mem="Total memory: 1000M\nFree memory: 900M\n",
        )
        findings = analyze(snapshot, Thresholds())
        memory = next(f for f in findings if f.id == "memory-usage")
        self.assertEqual(memory.severity, Severity.INFO)