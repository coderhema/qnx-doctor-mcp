"""Command-line interface for QNX Doctor (Python 3.11+, stdlib only)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import EXIT_CRITICAL, EXIT_ERROR, EXIT_OK, EXIT_WARNINGS, __version__
from .ai import explain, local_explanation
from .analyzer import analyze, highest_severity, summary_counts
from .builder import build_and_run
from .collector import collect_to_bundle, snapshot_from_bundle
from .config import Config, ConfigError, load_config, write_example_config
from .evidence import (
    EvidenceBundle,
    create_bundle,
    write_command_evidence,
    write_report,
    write_transcript,
)
from .models import AIResult, BuildTestResult, CommandResult, Severity
from .qemu import QEMUError, QEMUManager
from .util import redact

DEFAULT_CONFIG = "qnx-doctor.toml"


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return EXIT_ERROR
    except Exception as exc:  # keep CLI failures readable, never print secrets
        print(f"error: {redact(f'{type(exc).__name__}: {exc}')}", file=sys.stderr)
        return EXIT_ERROR


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qnx-doctor",
        description=(
            "Cautious diagnostics for a QNX 8.0 guest over SSH. "
            "Fixed read-only commands; evidence-first reports; fixes are never auto-run."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    init_parser = sub.add_parser("init-config", help="write a commented config template")
    init_parser.add_argument("--path", default=DEFAULT_CONFIG)
    init_parser.add_argument("--force", action="store_true")
    init_parser.set_defaults(handler=cmd_init_config)

    for name, help_text, handler in (
        ("diagnose", "collect evidence, analyze, optional build/AI, write report", cmd_diagnose),
        ("collect", "collect read-only evidence only (no build, no AI)", cmd_collect),
    ):
        sub_parser = sub.add_parser(name, help=help_text)
        _add_run_arguments(sub_parser)
        sub_parser.set_defaults(handler=handler)

    analyze_parser = sub.add_parser(
        "analyze",
        help="re-analyze an existing evidence directory without touching the guest",
    )
    analyze_parser.add_argument("--run-dir", required=True)
    analyze_parser.add_argument("--config", default=None)
    analyze_parser.add_argument("--output", default=None, help="write report JSON here")
    analyze_parser.set_defaults(handler=cmd_analyze)

    simulate_parser = sub.add_parser(
        "simulate",
        help="run the pipeline on a SIMULATED fixture (not QNX evidence)",
    )
    simulate_parser.add_argument("--fixture", required=True, help="fixture directory")
    simulate_parser.add_argument("--output-dir", default="qnx-doctor-runs")
    simulate_parser.set_defaults(handler=cmd_simulate)

    return parser


def _add_run_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", default=DEFAULT_CONFIG)
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--start-qemu", action="store_true", help="start configured QEMU first")
    parser.add_argument("--no-build", action="store_true", help="skip qcc compile/run")
    parser.add_argument("--no-ai", action="store_true", help="skip AI explanation")
    parser.add_argument("--build", dest="force_build", action="store_true", help="run build test")


def cmd_init_config(args: argparse.Namespace) -> int:
    destination = write_example_config(args.path, force=args.force)
    print(f"wrote {destination}")
    print("Next: edit placeholders, then run `python -m qnx_doctor diagnose`.")
    return EXIT_OK


def _load(args: argparse.Namespace) -> Config:
    config = load_config(args.config)
    if getattr(args, "output_dir", None):
        config.output.directory = args.output_dir
    return config


def cmd_collect(args: argparse.Namespace) -> int:
    config = _load(args)
    bundle = create_bundle(config)
    transcript = [f"qnx-doctor {__version__} collect", f"started {bundle.started_at}"]
    qemu = QEMUManager(config.qemu, config.ssh, log_path=bundle.directory / "qemu-console.log")
    exit_code = EXIT_OK
    try:
        if args.start_qemu:
            transcript.append("starting user-configured QEMU")
            qemu.start()
        results, errors = collect_to_bundle(config, bundle)
        snapshot = snapshot_from_bundle(bundle)
        findings = analyze(snapshot, config.thresholds)
        exit_code = _severity_exit(findings, errors)
        _write_common_report(
            bundle,
            config=config,
            snapshot=snapshot,
            findings=findings,
            command_results=results,
            build_result=None,
            ai_result=AIResult(enabled=False),
            local_summary=local_explanation(findings),
            exit_code=exit_code,
            errors=errors,
            transcript=transcript,
        )
        _print_summary(bundle, snapshot, findings, errors, ai_used=False)
    finally:
        if args.start_qemu:
            qemu.stop()
    return exit_code


def cmd_diagnose(args: argparse.Namespace) -> int:
    config = _load(args)
    bundle = create_bundle(config)
    transcript = [f"qnx-doctor {__version__} diagnose", f"started {bundle.started_at}"]
    qemu = QEMUManager(config.qemu, config.ssh, log_path=bundle.directory / "qemu-console.log")
    errors: list[str] = []
    build_result: BuildTestResult | None = None
    try:
        if args.start_qemu:
            transcript.append("starting user-configured QEMU")
            try:
                qemu.start()
            except QEMUError as exc:
                errors.append(str(exc))
                _write_error_report(bundle, config, errors, transcript)
                print(f"QEMU error: {exc}", file=sys.stderr)
                return EXIT_ERROR

        results, errors = collect_to_bundle(config, bundle)
        snapshot = snapshot_from_bundle(bundle)
        findings = analyze(snapshot, config.thresholds)

        want_build = args.force_build or (config.build.enabled and not args.no_build)
        if want_build:
            transcript.append("running optional qcc build/run test")
            build_result = build_and_run(
                config.ssh,
                config.build,
                source=_source_path(config),
                work_dir=bundle.directory / "build",
            )
            if build_result.error:
                errors.append(f"build test: {build_result.error}")
            if build_result.compiled:
                transcript.append(
                    f"qcc target={build_result.target} ran={build_result.ran} "
                    f"passed={build_result.passed}"
                )

        local_summary = local_explanation(findings)
        ai_result = AIResult(enabled=False)
        if config.ai.enabled and not args.no_ai:
            transcript.append("requesting AI explanation")
            ai_result = explain(snapshot, findings, config.ai)
            if ai_result.error:
                errors.append(f"AI explanation: {ai_result.error}")
                transcript.append("AI unavailable; deterministic local analysis retained")
        elif args.no_ai:
            ai_result = AIResult(enabled=config.ai.enabled, model=config.ai.model)

        exit_code = _severity_exit(findings, errors)
        _write_common_report(
            bundle,
            config=config,
            snapshot=snapshot,
            findings=findings,
            command_results=results,
            build_result=build_result,
            ai_result=ai_result,
            local_summary=local_summary,
            exit_code=exit_code,
            errors=errors,
            transcript=transcript,
        )
        _print_summary(bundle, snapshot, findings, errors, ai_used=ai_result.ok)
    finally:
        if args.start_qemu:
            qemu.stop()
    return exit_code


def cmd_analyze(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir)
    if not run_dir.is_dir():
        print(f"run directory not found: {run_dir}", file=sys.stderr)
        return EXIT_ERROR
    if args.config:
        config = load_config(args.config)
    else:
        config = Config()
        config.ssh.host = "reanalysis"
    bundle = EvidenceBundle(
        directory=run_dir,
        raw_directory=run_dir / "raw",
        started_at="",
        simulated=run_dir.name.endswith("-simulated"),
    )
    if not bundle.raw_directory.is_dir():
        print(f"no raw/ directory in {run_dir}", file=sys.stderr)
        return EXIT_ERROR
    snapshot = snapshot_from_bundle(bundle)
    findings = analyze(snapshot, config.thresholds)
    summary = local_explanation(findings)
    exit_code = _severity_exit(findings, [])
    if args.output:
        output = Path(args.output)
        payload = {
            "simulated_evidence": bundle.simulated,
            "qnx_version": snapshot.qnx_version,
            "findings": [f.to_dict() for f in findings],
            "local_summary": summary,
        }
        output.write_text(redact(json.dumps(payload, indent=2)) + "\n", encoding="utf-8")
        print(f"wrote {output}")
    print(summary)
    return exit_code


def cmd_simulate(args: argparse.Namespace) -> int:
    fixture = Path(args.fixture)
    if not fixture.is_dir():
        print(f"fixture directory not found: {fixture}", file=sys.stderr)
        return EXIT_ERROR
    config = Config()
    config.ssh.host = "simulated.invalid"
    config.build.enabled = False
    bundle = create_bundle(config, root=Path(args.output_dir), simulated=True)
    for source in sorted(fixture.iterdir()):
        if source.is_file():
            (bundle.raw_directory / source.name).write_text(
                source.read_text(encoding="utf-8", errors="replace"),
                encoding="utf-8",
                errors="replace",
            )
    snapshot = snapshot_from_bundle(bundle)
    findings = analyze(snapshot, config.thresholds)
    summary = local_explanation(findings)
    exit_code = _severity_exit(findings, [])
    _write_common_report(
        bundle,
        config=config,
        snapshot=snapshot,
        findings=findings,
        command_results=[],
        build_result=BuildTestResult(
            attempted=False,
            error="simulation: no qcc build/run performed",
        ),
        ai_result=AIResult(enabled=False),
        local_summary=summary,
        exit_code=exit_code,
        errors=[],
        transcript=["qnx-doctor simulate", "SIMULATED fixture; not QNX execution evidence"],
    )
    _print_summary(bundle, snapshot, findings, [], ai_used=False)
    return exit_code


def _source_path(config: Config) -> Path:
    if config.build.source:
        return Path(config.build.source)
    return Path(__file__).resolve().parent.parent / "samples" / "hello_qnx.c"


def _severity_exit(findings: list, errors: list[str]) -> int:
    severity = highest_severity(findings)
    if severity is Severity.CRITICAL:
        return EXIT_CRITICAL
    if severity is Severity.WARNING:
        return EXIT_WARNINGS
    return EXIT_OK


def _write_common_report(
    bundle: EvidenceBundle,
    *,
    config: Config,
    snapshot,
    findings: list,
    command_results: list[CommandResult],
    build_result: BuildTestResult | None,
    ai_result: AIResult,
    local_summary: str,
    exit_code: int,
    errors: list[str],
    transcript: list[str],
) -> None:
    write_report(
        bundle,
        config=config,
        snapshot=snapshot,
        findings=findings,
        command_results=command_results,
        build_result=build_result,
        ai_result=ai_result,
        local_summary=local_summary,
        exit_code=exit_code,
        errors=errors,
    )
    write_transcript(bundle, transcript)


def _write_error_report(
    bundle: EvidenceBundle, config: Config, errors: list[str], transcript: list[str]
) -> None:
    from .models import Snapshot

    snapshot = Snapshot()
    write_report(
        bundle,
        config=config,
        snapshot=snapshot,
        findings=[],
        command_results=[],
        build_result=None,
        ai_result=AIResult(enabled=False),
        local_summary="No diagnostics were collected.",
        exit_code=EXIT_ERROR,
        errors=errors,
    )
    write_transcript(bundle, transcript)


def _print_summary(
    bundle: EvidenceBundle,
    snapshot,
    findings: list,
    errors: list[str],
    *,
    ai_used: bool,
) -> None:
    counts = summary_counts(findings)
    label = "SIMULATED" if bundle.simulated else "LIVE"
    print(f"[{label}] evidence: {bundle.directory}")
    print(f"reported kernel: {snapshot.qnx_version or '(unknown)'}")
    print(
        f"findings: {counts['critical']} critical, {counts['warning']} warning, "
        f"{counts['info']} info"
    )
    for finding in findings:
        if finding.severity is not Severity.INFO:
            print(f"  [{finding.severity.value}] {finding.title}")
    print(f"AI explanation: {'yes' if ai_used else 'no (local deterministic analyzer)'}")
    for error in errors:
        print(f"  note: {error}")
    print("suggestions are advisory only; QNX Doctor never executes fixes")


if __name__ == "__main__":
    raise SystemExit(main())