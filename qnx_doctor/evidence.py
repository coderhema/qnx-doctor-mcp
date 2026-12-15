"""Timestamped raw evidence and JSON report writer."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import SCHEMA_VERSION
from .commands import READ_ONLY_COMMANDS
from .config import Config
from .models import AIResult, BuildTestResult, CommandResult, Finding, Snapshot
from .util import redact


@dataclass(slots=True)
class EvidenceBundle:
    directory: Path
    raw_directory: Path
    started_at: str
    finished_at: str = ""
    simulated: bool = False

    def raw_path(self, name: str) -> Path:
        return self.raw_directory / name

    def write_json(self, name: str, payload: Any) -> Path:
        path = self.directory / name
        path.write_text(redact(json.dumps(payload, indent=2, ensure_ascii=False)) + "\n", encoding="utf-8")
        return path


def create_bundle(config: Config, *, root: Path | None = None, simulated: bool = False) -> EvidenceBundle:
    base = root or Path(config.output.directory)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    suffix = "-simulated" if simulated else ""
    directory = base / f"{stamp}{suffix}"
    counter = 1
    while directory.exists():
        counter += 1
        directory = base / f"{stamp}{suffix}-{counter}"
    raw = directory / "raw"
    raw.mkdir(parents=True, exist_ok=False)
    return EvidenceBundle(
        directory=directory,
        raw_directory=raw,
        started_at=datetime.now(timezone.utc).isoformat(),
        simulated=simulated,
    )


def write_command_evidence(
    bundle: EvidenceBundle,
    spec_name: str,
    result: CommandResult,
    stdout: str,
    stderr: str,
) -> None:
    safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in spec_name)
    (bundle.raw_directory / f"{safe_name}.stdout.txt").write_text(
        stdout, encoding="utf-8", errors="replace"
    )
    (bundle.raw_directory / f"{safe_name}.stderr.txt").write_text(
        stderr, encoding="utf-8", errors="replace"
    )
    result.stdout_file = f"raw/{safe_name}.stdout.txt"
    result.stderr_file = f"raw/{safe_name}.stderr.txt"


def write_report(
    bundle: EvidenceBundle,
    *,
    config: Config,
    snapshot: Snapshot,
    findings: list[Finding],
    command_results: list[CommandResult],
    build_result: BuildTestResult | None,
    ai_result: AIResult,
    local_summary: str,
    exit_code: int,
    errors: list[str],
) -> Path:
    bundle.finished_at = bundle.finished_at or _now()
    report = {
        "schema_version": SCHEMA_VERSION,
        "tool": "qnx-doctor",
        "tool_version": _version(),
        "simulated_evidence": bundle.simulated,
        "notice": (
            "SIMULATED FIXTURE: this report was generated from fake output. "
            "It was NOT captured from a QNX system and is not evidence of QNX execution."
            if bundle.simulated
            else (
                "Generated from live command output captured by QNX Doctor. "
                "Review raw files; this JSON is an index, not a substitute for evidence."
            )
        ),
        "started_at": bundle.started_at,
        "finished_at": bundle.finished_at,
        "exit_code": exit_code,
        "errors": errors,
        "target": {
            "qnx_version_reported": snapshot.qnx_version,
            "expected": "QNX 8.0 guest (user-configured QEMU/SSH)",
            "ssh_host": config.ssh.host,
            "ssh_port": config.ssh.port,
        },
        "configuration": config.safe_summary(),
        "fixed_read_only_commands": [
            {"name": spec.name, "argv": list(spec.argv), "description": spec.description}
            for spec in READ_ONLY_COMMANDS
        ],
        "commands": [r.to_dict() for r in command_results],
        "parsed": snapshot.to_dict(),
        "findings": [f.to_dict() for f in findings],
        "build_test": build_result.to_dict() if build_result else None,
        "ai": ai_result.to_dict(),
        "local_summary": local_summary,
        "safety": {
            "shell": False,
            "auto_execute_fixes": False,
            "remote_commands": "fixed read-only list plus the user-configured build artifact",
            "secrets": "QNX_DOCTOR_AI_API_KEY is never written to the report",
        },
    }
    return bundle.write_json("report.json", report)


def write_transcript(bundle: EvidenceBundle, lines: list[str]) -> Path:
    text = redact("\n".join(lines)).rstrip() + "\n"
    path = bundle.directory / "run.log"
    path.write_text(text, encoding="utf-8")
    return path


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _version() -> str:
    from . import __version__

    return __version__