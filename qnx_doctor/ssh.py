"""SSH helpers built on the OpenSSH client via subprocess argument lists.

No shell=True. Host/user/port are validated in config.py. Remote diagnostic
commands come only from the fixed READ_ONLY_COMMANDS tuple.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from .commands import CommandSpec
from .config import SSHConfig
from .models import CommandResult
from .util import utc_now_iso


class SSHError(RuntimeError):
    pass


def ssh_base_args(ssh: SSHConfig) -> list[str]:
    args = [
        "ssh",
        "-T",
        "-p",
        str(ssh.port),
        "-o",
        f"ConnectTimeout={ssh.connect_timeout_s}",
        "-o",
        f"StrictHostKeyChecking={ssh.strict_host_key_checking}",
        "-o",
        "BatchMode=yes",
        "-o",
        "LogLevel=ERROR",
    ]
    if ssh.known_hosts:
        args.extend(["-o", f"UserKnownHostsFile={ssh.known_hosts}"])
    if ssh.identity_file:
        args.extend(["-i", ssh.identity_file, "-o", "IdentitiesOnly=yes"])
    args.append(f"{ssh.user}@{ssh.host}")
    return args


def scp_base_args(ssh: SSHConfig) -> list[str]:
    args = [
        "scp",
        "-P",
        str(ssh.port),
        "-o",
        f"ConnectTimeout={ssh.connect_timeout_s}",
        "-o",
        f"StrictHostKeyChecking={ssh.strict_host_key_checking}",
        "-o",
        "BatchMode=yes",
        "-o",
        "LogLevel=ERROR",
    ]
    if ssh.known_hosts:
        args.extend(["-o", f"UserKnownHostsFile={ssh.known_hosts}"])
    if ssh.identity_file:
        args.extend(["-i", ssh.identity_file, "-o", "IdentitiesOnly=yes"])
    return args


def run_ssh_command(
    ssh: SSHConfig,
    argv: list[str],
    *,
    timeout_s: int | None = None,
    stdout_path: Path | None = None,
    stderr_path: Path | None = None,
) -> CommandResult:
    """Run a fixed command on the guest. argv must be a list of safe tokens."""
    if not argv or any(not token or "\x00" in token for token in argv):
        raise SSHError("refusing to run an empty or invalid remote argv")
    full_argv = ssh_base_args(ssh) + ["--"] + argv
    started = utc_now_iso()
    try:
        completed = subprocess.run(
            full_argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s or ssh.command_timeout_s,
            check=False,
        )
        stdout, stderr = completed.stdout, completed.stderr
        result = CommandResult(
            name=" ".join(argv),
            argv=full_argv,
            exit_code=completed.returncode,
            started_at=started,
            duration_s=0.0,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = _as_text(exc.stdout)
        stderr = _as_text(exc.stderr)
        result = CommandResult(
            name=" ".join(argv),
            argv=full_argv,
            exit_code=None,
            started_at=started,
            duration_s=float(timeout_s or ssh.command_timeout_s),
            timed_out=True,
            error=f"remote command timed out after {timeout_s or ssh.command_timeout_s}s",
        )
    except FileNotFoundError as exc:
        stdout, stderr = "", ""
        result = CommandResult(
            name=" ".join(argv),
            argv=full_argv,
            exit_code=None,
            started_at=started,
            duration_s=0.0,
            error=f"OpenSSH client not found: {exc}",
        )

    if stdout_path is not None:
        stdout_path.write_text(stdout, encoding="utf-8", errors="replace")
        result.stdout_file = stdout_path.name
    if stderr_path is not None:
        stderr_path.write_text(stderr, encoding="utf-8", errors="replace")
        result.stderr_file = stderr_path.name
    return result


def run_ssh_capture(
    ssh: SSHConfig, argv: list[str], *, timeout_s: int | None = None
) -> tuple[CommandResult, str, str]:
    """Run a command and return (result, stdout, stderr) without writing files."""
    if not argv or any(not token or "\x00" in token for token in argv):
        raise SSHError("refusing to run an empty or invalid remote argv")
    full_argv = ssh_base_args(ssh) + ["--"] + argv
    started = utc_now_iso()
    try:
        completed = subprocess.run(
            full_argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s or ssh.command_timeout_s,
            check=False,
        )
        result = CommandResult(
            name=" ".join(argv),
            argv=full_argv,
            exit_code=completed.returncode,
            started_at=started,
            duration_s=0.0,
        )
        return result, completed.stdout, completed.stderr
    except subprocess.TimeoutExpired as exc:
        return (
            CommandResult(
                name=" ".join(argv),
                argv=full_argv,
                exit_code=None,
                started_at=started,
                duration_s=float(timeout_s or ssh.command_timeout_s),
                timed_out=True,
                error=f"timed out after {timeout_s or ssh.command_timeout_s}s",
            ),
            _as_text(exc.stdout),
            _as_text(exc.stderr),
        )
    except FileNotFoundError as exc:
        return (
            CommandResult(
                name=" ".join(argv),
                argv=full_argv,
                exit_code=None,
                started_at=started,
                duration_s=0.0,
                error=f"OpenSSH client not found: {exc}",
            ),
            "",
            "",
        )


def probe_ssh(ssh: SSHConfig, *, timeout_s: int = 10) -> bool:
    """Readiness probe: run `uname` over SSH and require exit code 0."""
    result, stdout, _ = run_ssh_capture(ssh, ["uname"], timeout_s=timeout_s)
    return result.ok and bool(stdout.strip())


def copy_file(ssh: SSHConfig, local: Path, remote_path: str) -> CommandResult:
    """Copy a local file to a validated absolute POSIX remote path."""
    if not remote_path.startswith("/") or any(
        ch in remote_path for ch in ("\x00", "\n", ";", "&", "|", "`", "$")
    ):
        raise SSHError(f"unsafe remote path: {remote_path!r}")
    argv = scp_base_args(ssh) + [str(local), f"{ssh.user}@{ssh.host}:{remote_path}"]
    started = utc_now_iso()
    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )
        return CommandResult(
            name=f"scp {local.name} -> {remote_path}",
            argv=argv,
            exit_code=completed.returncode,
            started_at=started,
            duration_s=0.0,
            error=None if completed.returncode == 0 else completed.stderr.strip()[:500],
        )
    except subprocess.TimeoutExpired:
        return CommandResult(
            name=f"scp {local.name} -> {remote_path}",
            argv=argv,
            exit_code=None,
            started_at=started,
            duration_s=120.0,
            timed_out=True,
            error="scp timed out",
        )
    except FileNotFoundError as exc:
        return CommandResult(
            name=f"scp {local.name} -> {remote_path}",
            argv=argv,
            exit_code=None,
            started_at=started,
            duration_s=0.0,
            error=f"OpenSSH client not found: {exc}",
        )


def _as_text(value: bytes | str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value