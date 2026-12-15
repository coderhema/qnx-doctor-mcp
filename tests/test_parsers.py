"""Parser tests using SIMULATED QNX output only."""

from __future__ import annotations

import unittest
from pathlib import Path

from qnx_doctor.parsers import (
    build_snapshot,
    parse_df,
    parse_free,
    parse_pidin,
    parse_pidin_mem,
    parse_size,
    parse_slog2info,
    parse_uname,
)

FIXTURES = Path(__file__).parent / "fixtures" / "simulated_qnx8"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class SizeTests(unittest.TestCase):
    def test_parses_units(self) -> None:
        self.assertEqual(parse_size("512"), 512)
        self.assertEqual(parse_size("512K"), 512 * 1024)
        self.assertEqual(parse_size("1.5G"), int(1.5 * 1024**3))
        self.assertEqual(parse_size("2GiB"), 2 * 1024**3)
        self.assertIsNone(parse_size("not-a-size"))


class PidinTests(unittest.TestCase):
    def test_parses_simulated_processes(self) -> None:
        processes, warnings = parse_pidin(fixture("pidin.stdout.txt"))
        names = {p.name for p in processes}
        self.assertIn("/proc/boot/procnto-smp-instr", names)
        self.assertIn("/usr/sbin/slog2", names)
        self.assertIn("/usr/bin/sensor_app", names)
        self.assertEqual(len(processes), 7)
        sensor = next(p for p in processes if p.pid == 16400)
        self.assertEqual(sensor.thread_count, 8)
        self.assertEqual(warnings, [])

    def test_empty_output_warns(self) -> None:
        processes, warnings = parse_pidin("")
        self.assertEqual(processes, [])
        self.assertTrue(warnings)

    def test_ignores_comments_and_header(self) -> None:
        processes, _ = parse_pidin("# comment\n     pid name\n 42 /bin/test\n")
        self.assertEqual([p.pid for p in processes], [42])


class MemoryTests(unittest.TestCase):
    def test_pidin_mem_simulated(self) -> None:
        memory = parse_pidin_mem(fixture("pidin_mem.stdout.txt"))
        self.assertIsNotNone(memory)
        assert memory is not None
        self.assertEqual(memory.total_bytes, 1024 * 1024**2)
        self.assertEqual(memory.free_bytes, 128 * 1024**2)
        self.assertAlmostEqual(memory.used_percent or 0, 87.5, places=1)

    def test_free_fallback(self) -> None:
        memory = parse_free(fixture("free.stdout.txt"))
        self.assertIsNotNone(memory)
        assert memory is not None
        self.assertEqual(memory.total_bytes, 1048576 * 1024)
        self.assertEqual(memory.used_bytes, 891289 * 1024)

    def test_unknown_memory_returns_none(self) -> None:
        self.assertIsNone(parse_pidin_mem("nothing useful here"))


class FilesystemTests(unittest.TestCase):
    def test_df_percentages(self) -> None:
        filesystems, warnings = parse_df(fixture("df.stdout.txt"))
        self.assertEqual(warnings, [])
        by_mount = {f.mount: f for f in filesystems}
        self.assertEqual(by_mount["/"].use_percent, 27)
        self.assertEqual(by_mount["/var"].use_percent, 94)
        self.assertEqual(by_mount["/var"].size_bytes, 1024**3)


class LogTests(unittest.TestCase):
    def test_slog2info_entries(self) -> None:
        entries, warnings = parse_slog2info(fixture("slog2info.stdout.txt"))
        self.assertEqual(warnings, [])
        self.assertEqual(len(entries), 5)
        self.assertIn("segmentation fault", entries[3].message)
        self.assertEqual(entries[3].severity, 1)


class SnapshotTests(unittest.TestCase):
    def test_build_snapshot_from_simulated_fixture(self) -> None:
        snapshot = build_snapshot(
            uname=fixture("uname.stdout.txt"),
            uptime=fixture("uptime.stdout.txt"),
            pidin=fixture("pidin.stdout.txt"),
            pidin_mem=fixture("pidin_mem.stdout.txt"),
            df=fixture("df.stdout.txt"),
            slog2info=fixture("slog2info.stdout.txt"),
        )
        self.assertIn("QNX", snapshot.qnx_version)
        self.assertEqual(len(snapshot.processes), 7)
        self.assertEqual(len(snapshot.filesystems), 3)
        self.assertIsNotNone(snapshot.memory)

    def test_uname_ignores_comment_line(self) -> None:
        # First line must be used; the fixture's second line is a notice.
        self.assertTrue(parse_uname(fixture("uname.stdout.txt")).startswith("QNX"))