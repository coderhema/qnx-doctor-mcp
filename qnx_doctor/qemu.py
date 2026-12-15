"""Optional user-configured QEMU start/stop with SSH readiness checks.

QNX's official quickstart uses mkqnximage (including --run and --getip),
not a hand-written qemu-system command. This module is for users who already
have a confirmed QEMU argv; it does not invent one.
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

from .config import QEMUConfig, SSHConfig
from .ssh import probe_ssh
from .util import utc_now_iso


class QEMUError(RuntimeError):
    pass


class QEMUManager:
    def __init__(
        self,
        config: QEMUConfig,
        ssh: SSHConfig,
        *,
        log_path: Path | None = None,
        sleeper=time.sleep,
        clock=time.monotonic,
    ) -> None:
        self.config = config
        self.ssh = ssh
        self.log_path = log_path
        self.sleeper = sleeper
        self.clock = clock
        self.process: subprocess.Popen[str] | None = None
        self.started_at = ""
        self.ready = False

    def start(self) -> bool:
        if not self.config.enabled:
            return True
        if not self.config.argv:
            raise QEMUError("qemu.argv is empty")
        if self.process and self.process.poll() is None:
            return self.wait_until_ready()

        stdout_target = subprocess.DEVNULL
        log_handle = None
        if self.log_path is not None:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            log_handle = self.log_path.open("w", encoding="utf-8", errors="replace")
            stdout_target = log_handle
        try:
            self.process = subprocess.Popen(
                self.config.argv,
                cwd=self.config.working_dir or None,
                stdin=subprocess.DEVNULL,
                stdout=stdout_target,
                stderr=subprocess.STDOUT,
                text=True,
                shell=False,
            )
        except FileNotFoundError as exc:
            if log_handle:
                log_handle.close()
            raise QEMUError(
                f"QEMU executable not found: {self.config.argv[0]}. "
                "Install QEMU or use mkqnximage and set qemu.enabled=false."
            ) from exc
        finally:
            # The child inherits the file descriptor; parent can close its copy.
            if log_handle is not None:
                log_handle.close()
        self.started_at = utc_now_iso()
        if self.config.pid_file:
            Path(self.config.pid_file).write_text(str(self.process.pid), encoding="ascii")
        self.ready = self.wait_until_ready()
        return self.ready

    def wait_until_ready(self) -> bool:
        deadline = self.clock() + self.config.readiness_timeout_s
        while self.clock() < deadline:
            if self.process is not None and self.process.poll() is not None:
                raise QEMUError(
                    f"QEMU exited early with code {self.process.returncode}. "
                    "Check the QEMU console log and your configured argv."
                )
            if probe_ssh(self.ssh, timeout_s=min(self.ssh.connect_timeout_s, 10)):
                return True
            self.sleeper(self.config.readiness_interval_s)
        raise QEMUError(
            f"QNX guest did not answer SSH within {self.config.readiness_timeout_s}s. "
            "Check QEMU networking/port forwarding and the QNX image credentials."
        )

    def stop(self) -> None:
        if not self.config.enabled:
            return
        if self.config.stop_argv:
            try:
                subprocess.run(
                    self.config.stop_argv,
                    cwd=self.config.working_dir or None,
                    capture_output=True,
                    text=True,
                    timeout=60,
                    check=False,
                    shell=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
        process = self.process
        if process is None:
            return
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
        self.process = None
        if self.config.pid_file:
            try:
                Path(self.config.pid_file).unlink()
            except FileNotFoundError:
                pass

    def __enter__(self) -> QEMUManager:
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()