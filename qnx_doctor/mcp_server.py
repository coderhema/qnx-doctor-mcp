"""QNX Doctor Model Context Protocol server.

Primary interface: a local stdio MCP server exposing safe, read-only QNX 8.0
diagnostic tools plus an explicitly approved qcc build/run tool. The server
uses the official MCP Python SDK (FastMCP). Diagnostics are fixed commands
over OpenSSH; there is no arbitrary remote shell tool.

Run:
    python -m qnx_doctor.mcp_server
    qnx-doctor-mcp                 # console script after installation

Configuration:
    QNX_DOCTOR_CONFIG              path to qnx-doctor.toml
    QNX_DOCTOR_EVIDENCE_DIR        optional evidence root override
    QNX_DOCTOR_SIMULATED_FIXTURE   test/demo only; labels output as simulated
"""

from __future__ import annotations

import json
import logging
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from . import SCHEMA_VERSION, __version__
from .ai import local_explanation
from .analyzer import analyze, highest_severity, summary_counts
from .builder import build_and_run
from .commands import READ_ONLY_COMMANDS, CommandSpec
from .config import Config, ConfigError, load_config
from .evidence import EvidenceBundle, create_bundle, write_report
from .models import AIResult, BuildTestResult, CommandResult, Snapshot
from .parsers import build_snapshot
from .ssh import run_ssh_command
from .util import redact

LOG = logging.getLogger("qnx_doctor.mcp")
MAX_TEXT_CHARS = 12_000
MAX_LIST_ITEMS = 200

READ_ONLY_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=True,
)
BUILD_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=False,
    destructiveHint=False,
    idempotentHint=False,
    openWorldHint=True,
)


@dataclass(slots=True)
class ServerContext:
    """Runtime settings for one MCP server instance.

    A fixture directory is a test/demo affordance only. Every result produced
    from it is marked simulated_evidence=true and is never QNX proof.
    """

    config_path: str | None = None
    fixture_dir: Path | None = None
    evidence_dir: str | None = None
    _config: Config | None = field(default=None, init=False, repr=False)

    @classmethod
    def from_environment(cls) -> ServerContext:
        fixture = os.environ.get("QNX_DOCTOR_SIMULATED_FIXTURE", "").strip()
        return cls(
            config_path=os.environ.get("QNX_DOCTOR_CONFIG") or None,
            fixture_dir=Path(fixture) if fixture else None,
            evidence_dir=os.environ.get("QNX_DOCTOR_EVIDENCE_DIR") or None,
        )

    @property
    def simulated(self) -> bool:
        return self.fixture_dir is not None

    def get_config(self) -> Config:
        if self._config is not None:
            return self._config
        if self.simulated:
            config = Config()
            config.ssh.host = "simulated.invalid"
            config.ssh.user = "simulated"
            config.output.directory = self.evidence_dir or "qnx-doctor-evidence"
            config.build.enabled = True
        else:
            config = load_config(self.config_path)
            if self.evidence_dir:
                config.output.directory = self.evidence_dir
        if self.evidence_dir:
            config.output.directory = self.evidence_dir
        self._config = config
        return config

    def evidence_root(self) -> Path:
        return Path(self.get_config().output.directory).expanduser().resolve()


def create_server(context: ServerContext | None = None) -> FastMCP:
    """Create a configured FastMCP server. Tests use this with a fixture."""
    ctx = context or ServerContext.from_environment()
    mcp = FastMCP(
        "qnx-doctor",
        instructions=(
            "Safe QNX 8.0 diagnostics over SSH. Tools use a fixed read-only "
            "command allowlist and save timestamped evidence locally. "
            "qnx_build_and_run is optional and requires explicit user approval. "
            "Never auto-execute suggested fixes. Simulated fixture results are "
            "labeled and are not evidence of QNX execution."
        ),
    )

    def notice() -> str:
        if ctx.simulated:
            return (
                "SIMULATED FIXTURE: this output is invented test data, NOT captured "
                "from a QNX system and not evidence of QNX execution."
            )
        return (
            "Live output is captured from the configured QNX target. Raw evidence "
            "is saved locally; review it before drawing conclusions."
        )

    def base_payload(operation: str, bundle: EvidenceBundle) -> dict[str, Any]:
        return {
            "tool": f"qnx-doctor/{operation}",
            "tool_version": __version__,
            "schema_version": SCHEMA_VERSION,
            "simulated_evidence": bundle.simulated,
            "notice": notice(),
            "evidence_dir": str(bundle.directory),
            "evidence_uri": f"qnx://evidence/{bundle.directory.name}",
            "advisory": "Suggestions are for human review; no fix was executed.",
        }

    def error_payload(operation: str, message: str) -> dict[str, Any]:
        return {
            "tool": f"qnx-doctor/{operation}",
            "ok": False,
            "simulated_evidence": ctx.simulated,
            "error": redact(message),
            "notice": notice(),
        }

    def bundle_for(operation: str) -> EvidenceBundle:
        config = ctx.get_config()
        return create_bundle(config, root=Path(config.output.directory), simulated=ctx.simulated)

    def copy_fixture(bundle: EvidenceBundle, names: tuple[str, ...]) -> None:
        if ctx.fixture_dir is None:
            return
        for name in names:
            source = ctx.fixture_dir / f"{name}.stdout.txt"
            if source.is_file():
                (bundle.raw_directory / source.name).write_text(
                    source.read_text(encoding="utf-8", errors="replace"),
                    encoding="utf-8",
                    errors="replace",
                )
        notice_file = ctx.fixture_dir / "SIMULATED-NOTICE.txt"
        if notice_file.is_file():
            (bundle.raw_directory / notice_file.name).write_text(
                notice_file.read_text(encoding="utf-8", errors="replace"),
                encoding="utf-8",
                errors="replace",
            )

    def read_raw(bundle: EvidenceBundle, name: str) -> str:
        path = bundle.raw_directory / name
        return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""

    def snapshot_for(bundle: EvidenceBundle) -> Snapshot:
        return build_snapshot(
            uname=read_raw(bundle, "uname.stdout.txt"),
            uptime=read_raw(bundle, "uptime.stdout.txt"),
            pidin=read_raw(bundle, "pidin.stdout.txt"),
            pidin_mem=read_raw(bundle, "pidin_mem.stdout.txt"),
            free_text=read_raw(bundle, "free.stdout.txt"),
            df=read_raw(bundle, "df.stdout.txt"),
            slog2info=read_raw(bundle, "slog2info.stdout.txt"),
        )

    def collect(
        bundle: EvidenceBundle, specs: tuple[CommandSpec, ...]
    ) -> tuple[list[CommandResult], list[str]]:
        """Collect fixed commands, or copy their simulated equivalents."""
        config = ctx.get_config()
        results: list[CommandResult] = []
        errors: list[str] = []
        if ctx.simulated:
            copy_fixture(bundle, tuple(spec.name for spec in specs))
            return results, errors
        for spec in specs:
            result = run_ssh_command(
                config.ssh,
                list(spec.argv),
                timeout_s=max(spec.timeout_s, config.ssh.command_timeout_s),
                stdout_path=bundle.raw_directory / f"{spec.name}.stdout.txt",
                stderr_path=bundle.raw_directory / f"{spec.name}.stderr.txt",
            )
            results.append(result)
            if not result.ok:
                errors.append(
                    f"{spec.name}: exit={result.exit_code} "
                    f"error={result.error or 'non-zero exit'}"
                )
        return results, errors

    def finish(
        bundle: EvidenceBundle,
        *,
        operation: str,
        snapshot: Snapshot,
        command_results: list[CommandResult],
        build_result: BuildTestResult | None = None,
        errors: list[str] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        config = ctx.get_config()
        findings = analyze(snapshot, config.thresholds)
        counts = summary_counts(findings)
        exit_code = 2 if highest_severity(findings).value == "critical" else (
            1 if highest_severity(findings).value == "warning" else 0
        )
        report_path = write_report(
            bundle,
            config=config,
            snapshot=snapshot,
            findings=findings,
            command_results=command_results,
            build_result=build_result,
            ai_result=AIResult(enabled=False),
            local_summary=local_explanation(findings),
            exit_code=exit_code,
            errors=errors or [],
        )
        payload = base_payload(operation, bundle)
        payload.update(
            {
                "ok": not (errors or []),
                "qnx_version": snapshot.qnx_version,
                "findings_summary": counts,
                "findings": [f.to_dict() for f in findings],
                "report": str(report_path),
                "report_uri": f"qnx://evidence/{bundle.directory.name}/report",
                "errors": errors or [],
                "local_summary": local_explanation(findings),
            }
        )
        if extra:
            payload.update(extra)
        return _bounded(payload)

    def require_config() -> Config | None:
        try:
            return ctx.get_config()
        except ConfigError as exc:
            LOG.error("configuration error: %s", exc)
            return None

    @mcp.tool(
        name="qnx_system_info",
        title="Read QNX system information",
        description=(
            "Read QNX kernel/system identification with `uname -a` and basic "
            "uptime/load information. Use this first to confirm the configured "
            "QNX 8.0 target. Host/user/port come from server config; callers "
            "cannot supply arbitrary hosts."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def qnx_system_info() -> dict[str, Any]:
        config = require_config()
        if config is None:
            return error_payload(
                "qnx_system_info",
                "QNX Doctor is not configured. Set QNX_DOCTOR_CONFIG to a valid "
                "qnx-doctor.toml (run `qnx-doctor init-config` to create one).",
            )
        bundle = bundle_for("system-info")
        results, errors = collect(
            bundle, (_spec("uname"), _spec("uptime"))
        )
        snapshot = snapshot_for(bundle)
        payload = finish(
            bundle,
            operation="qnx_system_info",
            snapshot=snapshot,
            command_results=results,
            errors=errors,
            extra={
                "target": {
                    "host": config.ssh.host,
                    "port": config.ssh.port,
                    "user": config.ssh.user,
                    "strict_host_key_checking": config.ssh.strict_host_key_checking,
                },
                "connected": bool(snapshot.qnx_version) and not errors,
                "uptime": snapshot.uptime,
                "raw_excerpt": _truncate(
                    read_raw(bundle, "uname.stdout.txt")
                    + "\n"
                    + read_raw(bundle, "uptime.stdout.txt")
                ),
            },
        )
        return payload

    @mcp.tool(
        name="qnx_processes",
        title="List QNX processes",
        description=(
            "Run the fixed read-only `pidin` command on the configured QNX 8.0 "
            "target, parse process/thread information, and save raw evidence. "
            "Does not kill or modify processes."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def qnx_processes(limit: int = 100) -> dict[str, Any]:
        if not 1 <= limit <= MAX_LIST_ITEMS:
            return error_payload("qnx_processes", f"limit must be 1..{MAX_LIST_ITEMS}")
        if require_config() is None:
            return error_payload("qnx_processes", "QNX Doctor is not configured")
        bundle = bundle_for("processes")
        results, errors = collect(bundle, (_spec("pidin"),))
        snapshot = snapshot_for(bundle)
        processes = [p.to_dict() for p in snapshot.processes]
        return finish(
            bundle,
            operation="qnx_processes",
            snapshot=snapshot,
            command_results=results,
            errors=errors,
            extra={
                "process_count": len(processes),
                "processes": processes[:limit],
                "returned": min(limit, len(processes)),
                "truncated": len(processes) > limit,
                "raw_excerpt": _truncate(read_raw(bundle, "pidin.stdout.txt")),
            },
        )

    @mcp.tool(
        name="qnx_logs",
        title="Read QNX system logs",
        description=(
            "Run QNX 8.0's `slog2info` (not legacy sloginfo), save raw output, "
            "and optionally filter entries locally by substring. Read-only."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def qnx_logs(limit: int = 100, contains: str = "") -> dict[str, Any]:
        if not 1 <= limit <= 500:
            return error_payload("qnx_logs", "limit must be 1..500")
        if len(contains) > 200:
            return error_payload("qnx_logs", "contains filter must be at most 200 characters")
        if require_config() is None:
            return error_payload("qnx_logs", "QNX Doctor is not configured")
        bundle = bundle_for("logs")
        results, errors = collect(bundle, (_spec("slog2info"),))
        snapshot = snapshot_for(bundle)
        entries = snapshot.log_entries
        if contains:
            needle = contains.lower()
            entries = [entry for entry in entries if needle in entry.message.lower()]
        selected = entries[-limit:]
        return finish(
            bundle,
            operation="qnx_logs",
            snapshot=snapshot,
            command_results=results,
            errors=errors,
            extra={
                "entry_count": len(entries),
                "entries": [entry.to_dict() for entry in selected],
                "returned": len(selected),
                "truncated": len(entries) > len(selected),
                "filter": contains,
                "raw_excerpt": _truncate(read_raw(bundle, "slog2info.stdout.txt")),
            },
        )

    @mcp.tool(
        name="qnx_memory",
        title="Read QNX memory usage",
        description=(
            "Capture `pidin mem` and fallback `free -k`, parse memory totals, "
            "and save raw evidence. Read-only; does not clear caches or kill processes."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def qnx_memory() -> dict[str, Any]:
        if require_config() is None:
            return error_payload("qnx_memory", "QNX Doctor is not configured")
        bundle = bundle_for("memory")
        results, errors = collect(bundle, (_spec("pidin_mem"), _spec("free")))
        snapshot = snapshot_for(bundle)
        return finish(
            bundle,
            operation="qnx_memory",
            snapshot=snapshot,
            command_results=results,
            errors=errors,
            extra={
                "memory": snapshot.memory.to_dict() if snapshot.memory else None,
                "parse_warnings": list(snapshot.parse_warnings),
                "raw_excerpt": _truncate(
                    read_raw(bundle, "pidin_mem.stdout.txt")
                    or read_raw(bundle, "free.stdout.txt")
                ),
            },
        )

    @mcp.tool(
        name="qnx_diagnose",
        title="Run full read-only QNX diagnosis",
        description=(
            "Run the complete fixed read-only diagnostic set (uname, uptime, "
            "pidin, pidin mem, free -k, df -h, slog2info), including filesystem "
            "usage, analyze it locally, and write raw evidence plus report.json. "
            "No qcc build and no AI."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def qnx_diagnose() -> dict[str, Any]:
        if require_config() is None:
            return error_payload("qnx_diagnose", "QNX Doctor is not configured")
        bundle = bundle_for("diagnose")
        results, errors = collect(bundle, READ_ONLY_COMMANDS)
        snapshot = snapshot_for(bundle)
        return finish(
            bundle,
            operation="qnx_diagnose",
            snapshot=snapshot,
            command_results=results,
            errors=errors,
            extra={
                "uptime": snapshot.uptime,
                "process_count": len(snapshot.processes),
                "memory": snapshot.memory.to_dict() if snapshot.memory else None,
                "filesystems": [fs.to_dict() for fs in snapshot.filesystems],
                "log_entries_parsed": len(snapshot.log_entries),
                "parse_warnings": list(snapshot.parse_warnings),
            },
        )

    @mcp.tool(
        name="qnx_build_and_run",
        title="Build and run approved QNX C probe",
        description=(
            "OPTIONAL, not read-only. Requires user_approved=true. Cross-compiles "
            "the bundled QNX C probe (or configured build.source) with qcc, copies "
            "it with scp, and runs that probe on the QNX target. No arbitrary "
            "remote commands and no source code supplied by the caller."
        ),
        annotations=BUILD_ANNOTATIONS,
    )
    def qnx_build_and_run(user_approved: bool = False, run_on_target: bool = True) -> dict[str, Any]:
        if not user_approved:
            return error_payload(
                "qnx_build_and_run",
                "Refusing to build/run without explicit user approval. Ask the "
                "user first; then call again with user_approved=true.",
            )
        config = require_config()
        if config is None:
            return error_payload("qnx_build_and_run", "QNX Doctor is not configured")
        if ctx.simulated:
            return error_payload(
                "qnx_build_and_run",
                "Simulated fixture mode never compiles or runs code. Use a real "
                "QNX SDP 8.0 host and configured QNX 8.0 target for build evidence.",
            )
        source = Path(config.build.source) if config.build.source else (
            Path(__file__).resolve().parent.parent / "samples" / "hello_qnx.c"
        )
        bundle = bundle_for("build-and-run")
        build_result = build_and_run(
            config.ssh,
            config.build,
            source=source,
            work_dir=bundle.directory / "build",
            run_remote=run_on_target,
        )
        snapshot = Snapshot(qnx_version="")
        errors = [f"build test: {build_result.error}"] if build_result.error else []
        payload = finish(
            bundle,
            operation="qnx_build_and_run",
            snapshot=snapshot,
            command_results=[],
            build_result=build_result,
            errors=errors,
            extra={
                "user_approved": True,
                "run_on_target": run_on_target,
                "build_test": build_result.to_dict(),
                "source": str(source),
                "warning": (
                    "This tool copied and executed only the configured QNX probe. "
                    "It did not execute any diagnostic suggestion or AI advice."
                ),
            },
        )
        return payload

    @mcp.resource(
        "qnx://server/info",
        name="qnx-server-info",
        title="QNX Doctor server info",
        description="Server version, safety model, and configured evidence root.",
        mime_type="application/json",
    )
    def server_info() -> str:
        try:
            root = str(ctx.evidence_root())
            config_error = ""
        except ConfigError as exc:
            root = ""
            config_error = str(exc)
        return _json(
            {
                "name": "qnx-doctor",
                "version": __version__,
                "transport": "stdio",
                "simulated_evidence": ctx.simulated,
                "evidence_root": root,
                "config_error": config_error,
                "fixed_read_only_commands": [
                    {"name": spec.name, "argv": list(spec.argv)} for spec in READ_ONLY_COMMANDS
                ],
                "build_tool_requires_explicit_user_approval": True,
                "auto_execute_fixes": False,
                "arbitrary_remote_shell": False,
            }
        )

    @mcp.resource(
        "qnx://evidence",
        name="qnx-evidence-index",
        title="QNX evidence index",
        description="Recent local QNX Doctor evidence bundles and their report URIs.",
        mime_type="application/json",
    )
    def evidence_index() -> str:
        try:
            root = ctx.evidence_root()
        except ConfigError as exc:
            return _json({"error": str(exc), "runs": []})
        runs = []
        if root.is_dir():
            for path in sorted(root.iterdir(), reverse=True):
                if not path.is_dir() or not _safe_run_id(path.name):
                    continue
                runs.append(
                    {
                        "run_id": path.name,
                        "simulated": path.name.endswith("-simulated")
                        or "-simulated-" in path.name,
                        "report_uri": f"qnx://evidence/{path.name}/report",
                        "has_report": (path / "report.json").is_file(),
                    }
                )
                if len(runs) >= 50:
                    break
        return _json({"evidence_root": str(root), "runs": runs})

    @mcp.resource(
        "qnx://evidence/{run_id}/report",
        name="qnx-evidence-report",
        title="QNX evidence report",
        description="Read the report.json for a specific local evidence bundle.",
        mime_type="application/json",
    )
    def evidence_report(run_id: str) -> str:
        path = _evidence_file(ctx, run_id, "report.json")
        return path.read_text(encoding="utf-8", errors="replace") if path else _json(
            {"error": "report not found", "run_id": run_id}
        )

    @mcp.resource(
        "qnx://evidence/{run_id}/raw/{name}",
        name="qnx-evidence-raw",
        title="QNX raw evidence file",
        description=(
            "Read one allowlisted raw evidence file (fixed diagnostic names only)."
        ),
        mime_type="text/plain",
    )
    def evidence_raw(run_id: str, name: str) -> str:
        path = _evidence_file(ctx, run_id, name)
        if path is None:
            return "raw evidence file not found\n"
        text = path.read_text(encoding="utf-8", errors="replace")
        return _truncate(text)

    return mcp


def _spec(name: str) -> CommandSpec:
    for spec in READ_ONLY_COMMANDS:
        if spec.name == name:
            return spec
    raise KeyError(name)


def _safe_run_id(value: str) -> bool:
    return bool(value) and len(value) <= 80 and all(
        ch.isalnum() or ch in "-_" for ch in value
    )


def _evidence_file(ctx: ServerContext, run_id: str, name: str) -> Path | None:
    if not _safe_run_id(run_id):
        return None
    allowed = {f"{spec.name}.stdout.txt" for spec in READ_ONLY_COMMANDS}
    allowed |= {f"{spec.name}.stderr.txt" for spec in READ_ONLY_COMMANDS}
    allowed |= {"report.json", "run.log", "SIMULATED-NOTICE.txt"}
    if name not in allowed:
        return None
    try:
        root = ctx.evidence_root()
    except ConfigError:
        return None
    path = (root / run_id / ("raw/" + name if name != "report.json" and name != "run.log" else name)).resolve()
    try:
        path.relative_to(root)
    except ValueError:
        return None
    return path if path.is_file() else None


def _truncate(text: str, limit: int = MAX_TEXT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n...[truncated {len(text) - limit} chars; full raw evidence retained]"


def _bounded(payload: dict[str, Any]) -> dict[str, Any]:
    """Redact secrets and bound large fields before returning over MCP."""
    redacted = json.loads(redact(json.dumps(payload, ensure_ascii=False)))
    for key in ("raw_excerpt", "local_summary"):
        if isinstance(redacted.get(key), str):
            redacted[key] = _truncate(redacted[key])
    if isinstance(redacted.get("findings"), list):
        redacted["findings"] = redacted["findings"][:50]
    return redacted


def _json(payload: Any) -> str:
    return redact(json.dumps(payload, indent=2, ensure_ascii=False)) + "\n"


def main() -> int:
    logging.basicConfig(
        level=os.environ.get("QNX_DOCTOR_LOG_LEVEL", "WARNING"),
        stream=sys.stderr,
        format="%(levelname)s %(name)s: %(message)s",
    )
    create_server().run(transport="stdio")
    return 0


# Module-level server for `mcp dev`, MCP inspectors, and test imports.
mcp = create_server()


if __name__ == "__main__":
    raise SystemExit(main())