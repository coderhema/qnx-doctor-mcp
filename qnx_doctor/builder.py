"""Optional QNX C build/run via qcc, scp, and ssh.

Uses QNX_HOST/QNX_TARGET from config or inherits the environment created by
sourcing qnxsdp-env.sh / qnxsdp-env.bat. qcc defaults to gcc_ntox86_64 on
QNX SDP 8.0; the target is passed explicitly as -V<target> for evidence.
"""

from __future__ import annotations

import os
import shlex
import subprocess
from pathlib import Path

from .config import BuildConfig, SSHConfig
from .models import BuildTestResult
from .ssh import copy_file, run_ssh_capture
from .util import utc_now_iso


class BuildError(RuntimeError):
    pass


def qcc_environment(config: BuildConfig) -> dict[str, str]:
    env = os.environ.copy()
    if config.qnx_host:
        env["QNX_HOST"] = config.qnx_host
    if config.qnx_target:
        env["QNX_TARGET"] = config.qnx_target
    env.setdefault("QNX_TARGET", env.get("QNX_TARGET", ""))
    return env


def qcc_version(config: BuildConfig, *, env: dict[str, str] | None = None) -> str:
    try:
        completed = subprocess.run(
            [config.compiler, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            check=False,
            env=env,
            shell=False,
        )
    except (FileNotFoundError, OSError):
        return ""
    output = (completed.stdout or "") + (completed.stderr or "")
    return output.strip().splitlines()[0][:200] if output.strip() else ""


def compile_test_program(
    config: BuildConfig,
    source: Path,
    work_dir: Path,
    *,
    env: dict[str, str] | None = None,
) -> tuple[bool, str, str, list[str], str]:
    work_dir.mkdir(parents=True, exist_ok=True)
    binary = work_dir / config.binary_name
    argv = [
        config.compiler,
        f"-V{config.target}",
        "-O2",
        "-Wall",
        "-Wextra",
        "-o",
        str(binary),
        str(source),
    ]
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
            env=env,
            shell=False,
        )
    except FileNotFoundError:
        return False, "", f"qcc not found: {config.compiler}", argv, started
    except subprocess.TimeoutExpired:
        return False, "", "qcc timed out after 120s", argv, started
    output = completed.stdout or ""
    errors = completed.stderr or ""
    return completed.returncode == 0 and binary.is_file(), output, errors, argv, started


def build_and_run(
    ssh: SSHConfig,
    config: BuildConfig,
    *,
    source: Path,
    work_dir: Path,
    run_remote: bool = True,
) -> BuildTestResult:
    result = BuildTestResult(
        attempted=True,
        target=config.target,
        compile_argv=[],
    )
    env = qcc_environment(config)
    result.qcc_version = qcc_version(config, env=env)
    if not result.qcc_version:
        result.error = (
            "qcc was not found or did not run. Source qnxsdp-env.sh (Linux) or "
            "qnxsdp-env.bat (Windows), or set build.qnx_host/build.qnx_target and "
            "build.compiler. See README."
        )
        return result

    compiled, stdout, stderr, argv, _ = compile_test_program(
        config, source, work_dir, env=env
    )
    result.compile_argv = argv
    result.stdout = stdout
    result.stderr = stderr
    if not compiled:
        result.error = "qcc compilation failed; see stdout/stderr"
        return result
    result.compiled = True

    if not run_remote:
        result.error = "compilation succeeded; remote run disabled"
        return result

    remote_dir = config.remote_dir.rstrip("/")
    mkdir_result, _, mkdir_err = run_ssh_capture(
        ssh, ["mkdir", "-p", remote_dir], timeout_s=15
    )
    if not mkdir_result.ok:
        result.error = f"could not create remote directory: {mkdir_err or mkdir_result.error}"
        return result

    remote_binary = f"{remote_dir}/{config.binary_name}"
    local_binary = work_dir / config.binary_name
    copy_result = copy_file(ssh, local_binary, remote_binary)
    if not copy_result.ok:
        result.error = f"scp failed: {copy_result.error}"
        return result

    run_result, run_out, run_err = run_ssh_capture(
        ssh, [remote_binary], timeout_s=config.run_timeout_s
    )
    result.ran = True
    result.run_exit_code = run_result.exit_code
    result.stdout = (result.stdout + "\n" + run_out).strip()
    result.stderr = (result.stderr + "\n" + run_err).strip()
    result.passed = run_result.ok and "QNX_DOCTOR_HELLO_OK" in run_out
    if not result.passed and result.error is None:
        result.error = (
            "remote program ran but did not print the expected marker "
            "QNX_DOCTOR_HELLO_OK"
            if run_result.ok
            else f"remote program failed: {run_result.error or run_err.strip()[:300]}"
        )
    return result


def shell_join(argv: list[str]) -> str:
    """Display helper for evidence text; never used to execute."""
    return shlex.join(argv)