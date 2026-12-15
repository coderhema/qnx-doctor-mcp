"""Parsers for QNX command output.

Parsing is best-effort. If a format is unexpected, the raw text is preserved
and the analyzer reports what it can. Real QNX 8.0 fixtures must be captured
with `qnx-doctor collect` and substituted into tests/fixtures/ before a live
demo; the shipped fixtures are explicitly simulated.
"""

from __future__ import annotations

import re

from .models import FilesystemInfo, LogEntry, MemoryInfo, ProcessInfo, Snapshot

_SIZE_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([KMGT]?)(?:i?B)?\s*$", re.IGNORECASE)
_MEM_VALUE_RE = re.compile(
    r"([0-9]+(?:\.[0-9]+)?)\s*([KMGT]?)(?:i?B)?", re.IGNORECASE
)
_PID_IN_PARENS = re.compile(r"\((\d+)\)")


def parse_size(text: str) -> int | None:
    """Parse values such as '1024', '512K', '1.5G', '2048M', '12GiB'."""
    if text is None:
        return None
    match = _SIZE_RE.match(text.replace(",", ""))
    if not match:
        return None
    value = float(match.group(1))
    unit = match.group(2).upper()
    factor = {"": 1, "K": 1024, "M": 1024**2, "G": 1024**3, "T": 1024**4}[unit]
    return int(value * factor)


def parse_uname(text: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line
    return ""


def parse_uptime(text: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line
    return ""


def parse_pidin(text: str) -> tuple[list[ProcessInfo], list[str]]:
    """Parse typical `pidin` output.

    QNX pidin prints process headers followed by thread rows. Common shapes:
        pidin: Processes
        pid	name
        12345  /usr/sbin/io-pkt-v4-hc
    or header lines with column names and rows like:
        1  1 0 0 0  0  0 0 0 0  /proc/boot/procnto-smp-instr
    Only process identity is extracted; raw output remains the evidence.
    """
    processes: list[ProcessInfo] = []
    warnings: list[str] = []
    seen: set[int] = set()

    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.lower().startswith(("pidin:", "pid ", "pid\t")):
            continue
        if set(stripped) <= set("-= "):
            continue

        parts = stripped.split()
        if len(parts) < 2:
            continue

        pid: int | None = None
        name = ""
        thread_count = 1
        states: list[str] = []

        if parts[0].isdigit():
            pid = int(parts[0])
            # Typical row: pid [tid pri ...] name; name is last field.
            name = parts[-1]
            if len(parts) >= 3 and parts[1].isdigit():
                thread_count = int(parts[1])
                states = [p for p in parts[2:-1] if not p.isdigit()]
        else:
            match = _PID_IN_PARENS.search(stripped)
            if match:
                pid = int(match.group(1))
                name = parts[0]
            else:
                warnings.append(f"unrecognized pidin line: {stripped[:100]}")
                continue

        if pid is None or pid <= 0 or not name:
            continue
        if name.lower() in {"name", "pid"}:
            continue
        if pid in seen:
            continue
        seen.add(pid)
        processes.append(
            ProcessInfo(
                pid=pid,
                name=name[:200],
                thread_count=max(1, thread_count),
                states=states[:10],
            )
        )

    if not processes:
        warnings.append("no processes parsed from pidin output")
    return processes, warnings


def parse_pidin_mem(text: str) -> MemoryInfo | None:
    """Best-effort `pidin mem` parser; returns None if shape is unknown."""
    total: int | None = None
    free: int | None = None
    for line in text.splitlines():
        lowered = line.lower()
        if total is None and ("total" in lowered or "memory" in lowered and "system" in lowered):
            numbers = _MEM_VALUE_RE.findall(line)
            if numbers:
                total = _size_from_match(numbers[0])
        if free is None and "free" in lowered:
            numbers = _MEM_VALUE_RE.findall(line)
            if numbers:
                free = _size_from_match(numbers[0])
    if total is None and free is None:
        return None
    used = total - free if total is not None and free is not None else None
    return MemoryInfo(total_bytes=total, used_bytes=used, free_bytes=free, source="pidin mem")


def parse_free(text: str) -> MemoryInfo | None:
    """Parse `free -k` (Linux-style kB). Values are converted to bytes."""
    for line in text.splitlines():
        parts = line.split()
        if not parts or parts[0].lower() not in {"mem:", "memory:"}:
            continue
        values = [int(p) for p in parts[1:] if p.isdigit()]
        if len(values) < 2:
            continue
        total_kib, used_kib = values[0], values[1]
        free_kib = values[2] if len(values) >= 3 else max(0, total_kib - used_kib)
        return MemoryInfo(
            total_bytes=total_kib * 1024,
            used_bytes=used_kib * 1024,
            free_bytes=free_kib * 1024,
            source="free -k",
            note="values interpreted as KiB",
        )
    return None


def parse_df(text: str) -> tuple[list[FilesystemInfo], list[str]]:
    filesystems: list[FilesystemInfo] = []
    warnings: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.lower().startswith(("filesystem", "mounted", "use%")):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        percent: float | None = None
        percent_index: int | None = None
        for index, part in enumerate(parts):
            if part.endswith("%") and part[:-1].replace(".", "", 1).isdigit():
                percent = float(part[:-1])
                percent_index = index
                break

        if percent_index is None:
            # QNX df without percentages: filesystem mount [size used avail]
            filesystems.append(FilesystemInfo(filesystem=parts[0], mount=parts[-1]))
            continue

        mount = parts[-1]
        fs = parts[0]
        size = used = available = None
        numeric_before = parts[1:percent_index]
        if len(numeric_before) >= 1:
            size = parse_size(numeric_before[0])
        if len(numeric_before) >= 2:
            used = parse_size(numeric_before[1])
        if len(numeric_before) >= 3:
            available = parse_size(numeric_before[2])
        filesystems.append(
            FilesystemInfo(
                filesystem=fs,
                mount=mount,
                size_bytes=size,
                used_bytes=used,
                available_bytes=available,
                use_percent=percent,
            )
        )
    if not filesystems:
        warnings.append("no filesystems parsed from df output")
    return filesystems, warnings

def parse_slog2info(text: str, *, limit: int = 2000) -> tuple[list[LogEntry], list[str]]:
    """Parse slog2info lines. Unknown lines are retained as raw messages."""
    entries: list[LogEntry] = []
    warnings: list[str] = []
    for raw_line in text.splitlines()[:limit]:
        line = raw_line.rstrip("\n")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        timestamp = ""
        severity: int | None = None
        message = line

        parts = line.split(None, 2)
        if parts:
            timestamp = parts[0]
        if len(parts) >= 2 and parts[1].isdigit():
            severity = int(parts[1])
        if len(parts) >= 3:
            message = parts[2]
        entries.append(
            LogEntry(timestamp=timestamp, severity=severity, message=message, raw=line)
        )
    if not entries:
        warnings.append("slog2info output had no log entries")
    return entries, warnings


def build_snapshot(
    *,
    uname: str = "",
    uptime: str = "",
    pidin: str = "",
    pidin_mem: str = "",
    free_text: str = "",
    df: str = "",
    slog2info: str = "",
) -> Snapshot:
    snapshot = Snapshot(qnx_version=parse_uname(uname), uptime=parse_uptime(uptime))

    if pidin:
        snapshot.processes, warnings = parse_pidin(pidin)
        snapshot.parse_warnings.extend(warnings)
    if df:
        snapshot.filesystems, warnings = parse_df(df)
        snapshot.parse_warnings.extend(warnings)
    if slog2info:
        snapshot.log_entries, warnings = parse_slog2info(slog2info)
        snapshot.parse_warnings.extend(warnings)

    memory = parse_pidin_mem(pidin_mem) if pidin_mem else None
    if memory is None and free_text:
        memory = parse_free(free_text)
    snapshot.memory = memory
    if memory is None:
        snapshot.parse_warnings.append(
            "memory usage unavailable from pidin mem/free output; raw output retained"
        )
    return snapshot


def _size_from_match(match: tuple[str, str]) -> int | None:
    return parse_size("".join(match))
