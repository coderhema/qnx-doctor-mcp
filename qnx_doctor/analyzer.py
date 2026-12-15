"""Deterministic local analyzer.

Findings are cautious observations, never commands to execute. Suggested
fixes are for a human to review. This analyzer is also the fallback when the
optional AI endpoint is disabled or unavailable.
"""

from __future__ import annotations

from collections import Counter

from .config import Thresholds
from .models import Finding, MemoryInfo, Severity, Snapshot

_CRASH_WORDS = ("segfault", "segmentation fault", "core dumped", "signal 11", "sigsegv")
_ERROR_WORDS = ("error", "failed", "failure", "fatal", "panic", "critical", "denied")
_WARN_WORDS = ("warn", "warning", "timeout", "timed out", "retry", "low memory", "oom")


def analyze(snapshot: Snapshot, thresholds: Thresholds | None = None) -> list[Finding]:
    thresholds = thresholds or Thresholds()
    findings: list[Finding] = []

    if not snapshot.qnx_version:
        findings.append(
            Finding(
                id="version-unknown",
                severity=Severity.WARNING,
                title="QNX version could not be read",
                detail="The uname output was empty or missing. This may mean collection failed.",
                suggestion=(
                    "Confirm SSH access and that `uname -a` works on the guest. "
                    "Do not treat this report as evidence of a QNX 8.0 target until "
                    "the version is captured."
                ),
            )
        )
    else:
        is_qnx = "qnx" in snapshot.qnx_version.lower()
        findings.append(
            Finding(
                id="qnx-version",
                severity=Severity.INFO,
                title="Guest kernel identification",
                detail=snapshot.qnx_version,
                suggestion=(
                    "Verify this identifies QNX 8.0 (or the version you intend to test). "
                    "If it does not look like QNX, check that ssh.host points at the QNX guest."
                ),
                evidence=["uname -a"],
            )
        )
        if not is_qnx:
            findings.append(
                Finding(
                    id="not-qnx",
                    severity=Severity.CRITICAL,
                    title="Target does not identify itself as QNX",
                    detail=(
                        "uname output did not contain 'QNX'. QNX Doctor is intended for "
                        "QNX 8.0 guests; results for another OS may be misleading."
                    ),
                    suggestion=(
                        "Check the configured SSH host/port and QEMU port forwarding. "
                        "Do not use this run as QNX evidence."
                    ),
                    evidence=["uname -a"],
                )
            )

    if not snapshot.processes:
        findings.append(
            Finding(
                id="processes-unavailable",
                severity=Severity.WARNING,
                title="No process information parsed",
                detail="The pidin output was empty or in an unexpected format.",
                suggestion=(
                    "Inspect the raw pidin file in the evidence directory. If the guest "
                    "is QNX, confirm `pidin` runs interactively, then capture real output "
                    "for the test fixtures."
                ),
                evidence=["pidin"],
            )
        )
    else:
        count = len(snapshot.processes)
        severity = Severity.INFO
        if count > thresholds.max_processes:
            severity = Severity.WARNING
        findings.append(
            Finding(
                id="process-count",
                severity=severity,
                title=f"Parsed {count} processes",
                detail=(
                    f"pidin reported {count} process entries. High process counts can "
                    "indicate leaked processes or an unexpectedly busy image."
                ),
                suggestion=(
                    "If the count is surprising, compare with a known-good boot and "
                    "review the named processes in the raw pidin output before taking action."
                ),
                evidence=["pidin"],
            )
        )
        busy = [p for p in snapshot.processes if p.thread_count > thresholds.max_threads_per_process]
        if busy:
            names = ", ".join(f"{p.name} (pid {p.pid}, {p.thread_count} threads)" for p in busy[:5])
            findings.append(
                Finding(
                    id="high-thread-count",
                    severity=Severity.WARNING,
                    title="Process with unusually many threads",
                    detail=names,
                    suggestion=(
                        "Investigate whether the process is under heavy load or leaking "
                        "threads. This is a hint, not a diagnosis; confirm with QNX tools "
                        "such as pidin and application logs."
                    ),
                    evidence=["pidin"],
                )
            )
        duplicates = [name for name, n in Counter(p.name for p in snapshot.processes).items() if n > 1]
        if duplicates:
            findings.append(
                Finding(
                    id="duplicate-process-names",
                    severity=Severity.INFO,
                    title="Multiple processes share a name",
                    detail=f"Names with multiple instances: {', '.join(sorted(duplicates)[:10])}",
                    suggestion=(
                        "This can be normal on QNX. Only investigate if you expected a "
                        "single instance of a service."
                    ),
                    evidence=["pidin"],
                )
            )

    findings.extend(_memory_findings(snapshot.memory, thresholds))
    findings.extend(_filesystem_findings(snapshot, thresholds))
    findings.extend(_log_findings(snapshot))

    if snapshot.parse_warnings:
        findings.append(
            Finding(
                id="parse-warnings",
                severity=Severity.INFO,
                title="Some output could not be parsed",
                detail="; ".join(snapshot.parse_warnings[:8]),
                suggestion=(
                    "Raw command output is preserved in the evidence directory. "
                    "Re-capture real QNX 8.0 output and update the parsers if a format differs."
                ),
                evidence=["raw evidence files"],
            )
        )

    return findings


def _memory_findings(memory: MemoryInfo | None, thresholds: Thresholds) -> list[Finding]:
    if memory is None:
        return [
            Finding(
                id="memory-unavailable",
                severity=Severity.INFO,
                title="Memory usage unavailable",
                detail="Neither `pidin mem` nor `free -k` yielded a parseable memory summary.",
                suggestion=(
                    "QNX 8.0 memory reporting differs by image. Keep the raw output and "
                    "use QNX-specific tools/docs to interpret it; do not invent a value."
                ),
                evidence=["pidin mem", "free -k"],
            )
        ]
    percent = memory.used_percent
    if percent is None:
        return [
            Finding(
                id="memory-partial",
                severity=Severity.INFO,
                title="Memory values partially parsed",
                detail=f"Source: {memory.source}. Total/free values were not both available.",
                suggestion="Review the raw memory output before drawing conclusions.",
                evidence=[memory.source],
            )
        ]
    severity = Severity.INFO
    if percent >= thresholds.memory_critical_percent:
        severity = Severity.CRITICAL
    elif percent >= thresholds.memory_warning_percent:
        severity = Severity.WARNING
    return [
        Finding(
            id="memory-usage",
            severity=severity,
            title=f"Memory use is approximately {percent:.1f}%",
            detail=(
                f"Source: {memory.source}. Total={_fmt_bytes(memory.total_bytes)}, "
                f"used={_fmt_bytes(memory.used_bytes)}, free={_fmt_bytes(memory.free_bytes)}."
            ),
            suggestion=(
                "If sustained high use is unexpected, identify the owning process from "
                "pidin output and check for leaks. Do not kill processes automatically."
                if severity is not Severity.INFO
                else "No action suggested; recorded for the report."
            ),
            evidence=[memory.source],
        )
    ]


def _filesystem_findings(snapshot: Snapshot, thresholds: Thresholds) -> list[Finding]:
    findings: list[Finding] = []
    for fs in snapshot.filesystems:
        if fs.use_percent is None:
            continue
        severity = Severity.INFO
        if fs.use_percent >= thresholds.disk_critical_percent:
            severity = Severity.CRITICAL
        elif fs.use_percent >= thresholds.disk_warning_percent:
            severity = Severity.WARNING
        if severity is Severity.INFO:
            continue
        findings.append(
            Finding(
                id=f"disk-full:{fs.mount}",
                severity=severity,
                title=f"Filesystem {fs.mount} is {fs.use_percent:.0f}% full",
                detail=f"Filesystem {fs.filesystem} mounted at {fs.mount}.",
                suggestion=(
                    "Review large/log files on the guest and free space deliberately. "
                    "QNX Doctor does not delete anything."
                ),
                evidence=["df -h"],
            )
        )
    if snapshot.filesystems:
        findings.append(
            Finding(
                id="filesystem-count",
                severity=Severity.INFO,
                title=f"Parsed {len(snapshot.filesystems)} filesystem entries",
                detail=", ".join(f"{f.mount} ({f.use_percent:.0f}%)" for f in snapshot.filesystems if f.use_percent is not None)
                or "No use percentages were available.",
                suggestion="No action suggested; recorded for the report.",
                evidence=["df -h"],
            )
        )
    return findings


def _log_findings(snapshot: Snapshot) -> list[Finding]:
    if not snapshot.log_entries:
        return []
    critical_hits = [
        e for e in snapshot.log_entries if any(word in e.message.lower() for word in _CRASH_WORDS)
    ]
    error_hits = [
        e for e in snapshot.log_entries if any(word in e.message.lower() for word in _ERROR_WORDS)
    ]
    warning_hits = [
        e for e in snapshot.log_entries if any(word in e.message.lower() for word in _WARN_WORDS)
    ]

    findings: list[Finding] = []
    if critical_hits:
        findings.append(
            Finding(
                id="log-crash-signals",
                severity=Severity.CRITICAL,
                title=f"{len(critical_hits)} log line(s) mention a crash",
                detail=_sample_messages(critical_hits),
                suggestion=(
                    "Inspect the named process and its core/log context on the guest. "
                    "A crash string can be historical; confirm whether it is current."
                ),
                evidence=["slog2info"],
            )
        )
    if error_hits:
        findings.append(
            Finding(
                id="log-errors",
                severity=Severity.WARNING if not critical_hits else Severity.INFO,
                title=f"{len(error_hits)} log line(s) mention errors/failures",
                detail=_sample_messages(error_hits),
                suggestion=(
                    "Correlate timestamps with the process list and recent changes. "
                    "These messages alone do not prove a current fault."
                ),
                evidence=["slog2info"],
            )
        )
    if warning_hits:
        findings.append(
            Finding(
                id="log-warnings",
                severity=Severity.INFO,
                title=f"{len(warning_hits)} log line(s) mention warnings/timeouts",
                detail=_sample_messages(warning_hits),
                suggestion="Review if the pattern repeats; isolated warnings may be benign.",
                evidence=["slog2info"],
            )
        )
    findings.append(
        Finding(
            id="log-volume",
            severity=Severity.INFO,
            title=f"Parsed {len(snapshot.log_entries)} slog2info entries",
            detail="Counts are based on captured text, which may be truncated by the command timeout.",
            suggestion="No action suggested; raw slog2info output is preserved as evidence.",
            evidence=["slog2info"],
        )
    )
    return findings


def _sample_messages(entries: list, limit: int = 3) -> str:
    return " | ".join(entry.message.strip()[:180] for entry in entries[:limit])


def _fmt_bytes(value: int | None) -> str:
    if value is None:
        return "unknown"
    units = ("B", "KiB", "MiB", "GiB", "TiB")
    size = float(value)
    for unit in units:
        if abs(size) < 1024 or unit == units[-1]:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{value} B"


def highest_severity(findings: list[Finding]) -> Severity:
    if not findings:
        return Severity.INFO
    return max((f.severity for f in findings), key=lambda s: s.rank)


def summary_counts(findings: list[Finding]) -> dict[str, int]:
    counts = {severity.value: 0 for severity in Severity}
    for finding in findings:
        counts[finding.severity.value] += 1
    return counts