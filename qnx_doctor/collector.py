"""Run the fixed read-only diagnostics and assemble a parsed snapshot."""

from __future__ import annotations

from .commands import READ_ONLY_COMMANDS
from .config import Config
from .evidence import EvidenceBundle
from .models import CommandResult
from .parsers import build_snapshot
from .ssh import run_ssh_command


def collect_to_bundle(config: Config, bundle: EvidenceBundle) -> tuple[list[CommandResult], list[str]]:
    """Collect each fixed command and save raw stdout/stderr immediately."""
    results: list[CommandResult] = []
    errors: list[str] = []
    for spec in READ_ONLY_COMMANDS:
        stdout_path = bundle.raw_directory / f"{spec.name}.stdout.txt"
        stderr_path = bundle.raw_directory / f"{spec.name}.stderr.txt"
        result = run_ssh_command(
            config.ssh,
            list(spec.argv),
            timeout_s=max(spec.timeout_s, config.ssh.command_timeout_s),
            stdout_path=stdout_path,
            stderr_path=stderr_path,
        )
        results.append(result)
        if not result.ok:
            errors.append(
                f"{spec.name}: exit={result.exit_code} "
                f"error={result.error or 'non-zero exit'}"
            )
    return results, errors


def snapshot_from_bundle(bundle: EvidenceBundle) -> object:
    def read(name: str) -> str:
        path = bundle.raw_directory / name
        return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""

    return build_snapshot(
        uname=read("uname.stdout.txt"),
        uptime=read("uptime.stdout.txt"),
        pidin=read("pidin.stdout.txt"),
        pidin_mem=read("pidin_mem.stdout.txt"),
        free_text=read("free.stdout.txt"),
        df=read("df.stdout.txt"),
        slog2info=read("slog2info.stdout.txt"),
    )