"""Small data types shared across QNX Doctor."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class Severity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"

    @property
    def rank(self) -> int:
        return {Severity.INFO: 0, Severity.WARNING: 1, Severity.CRITICAL: 2}[self]


@dataclass(slots=True)
class Finding:
    """One cautious, evidence-linked observation."""

    id: str
    severity: Severity
    title: str
    detail: str
    suggestion: str
    evidence: list[str] = field(default_factory=list)
    source: str = "local-analyzer"

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["severity"] = self.severity.value
        return data


@dataclass(slots=True)
class CommandResult:
    """Metadata about one executed command. Raw output lives in files."""

    name: str
    argv: list[str]
    exit_code: int | None
    started_at: str
    duration_s: float
    stdout_file: str | None = None
    stderr_file: str | None = None
    timed_out: bool = False
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out and self.error is None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["ok"] = self.ok
        return data


@dataclass(slots=True)
class ProcessInfo:
    pid: int
    name: str
    thread_count: int = 1
    states: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class MemoryInfo:
    total_bytes: int | None = None
    used_bytes: int | None = None
    free_bytes: int | None = None
    source: str = ""
    note: str = ""

    @property
    def used_percent(self) -> float | None:
        if not self.total_bytes or self.total_bytes <= 0:
            return None
        used = self.used_bytes
        if used is None and self.free_bytes is not None:
            used = self.total_bytes - self.free_bytes
        if used is None:
            return None
        return max(0.0, min(100.0, used * 100.0 / self.total_bytes))

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["used_percent"] = self.used_percent
        return data


@dataclass(slots=True)
class FilesystemInfo:
    filesystem: str
    mount: str
    size_bytes: int | None = None
    used_bytes: int | None = None
    available_bytes: int | None = None
    use_percent: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class LogEntry:
    timestamp: str
    severity: int | None
    message: str
    raw: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class Snapshot:
    """Parsed view of one collection run."""

    qnx_version: str = ""
    uptime: str = ""
    processes: list[ProcessInfo] = field(default_factory=list)
    memory: MemoryInfo | None = None
    filesystems: list[FilesystemInfo] = field(default_factory=list)
    log_entries: list[LogEntry] = field(default_factory=list)
    parse_warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "qnx_version": self.qnx_version,
            "uptime": self.uptime,
            "processes": [p.to_dict() for p in self.processes],
            "memory": self.memory.to_dict() if self.memory else None,
            "filesystems": [f.to_dict() for f in self.filesystems],
            "log_entries": [e.to_dict() for e in self.log_entries],
            "parse_warnings": list(self.parse_warnings),
        }


@dataclass(slots=True)
class BuildTestResult:
    attempted: bool = False
    compiled: bool = False
    ran: bool = False
    passed: bool = False
    target: str = ""
    qcc_version: str = ""
    compile_argv: list[str] = field(default_factory=list)
    run_exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class AIResult:
    enabled: bool = False
    attempted: bool = False
    ok: bool = False
    model: str = ""
    content: str = ""
    error: str | None = None
    disclaimer: str = (
        "AI output is advisory only. QNX Doctor never executes AI-suggested "
        "commands; review every suggestion before acting."
    )

    def to_dict(self) -> dict[str, Any]:
        # Deliberately no API key, headers, or request object.
        return asdict(self)