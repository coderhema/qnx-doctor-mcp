"""Configuration loading. Python 3.11+ tomllib, no third-party deps."""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]{0,251}[A-Za-z0-9])?$")
_USER_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_REMOTE_DIR_RE = re.compile(r"^/[A-Za-z0-9._/-]+$")
_TARGET_RE = re.compile(r"^[A-Za-z0-9_]+$")


class ConfigError(ValueError):
    """Raised when configuration is missing or unsafe."""


@dataclass(slots=True)
class SSHConfig:
    host: str = ""
    port: int = 22
    user: str = "qnxuser"
    identity_file: str = ""
    known_hosts: str = ""
    connect_timeout_s: int = 10
    command_timeout_s: int = 30
    strict_host_key_checking: str = "accept-new"

    def validate(self) -> None:
        if not self.host:
            raise ConfigError(
                "ssh.host is required. Set it to the QNX guest address "
                "(for the QNX quickstart, `mkqnximage --getip` prints it)."
            )
        if not _HOST_RE.fullmatch(self.host) or self.host.startswith("-"):
            raise ConfigError(f"ssh.host is not a safe hostname/IP: {self.host!r}")
        if not _USER_RE.fullmatch(self.user) or self.user.startswith("-"):
            raise ConfigError(f"ssh.user is not a safe user name: {self.user!r}")
        if not isinstance(self.port, int) or not 1 <= self.port <= 65535:
            raise ConfigError("ssh.port must be an integer from 1 to 65535")
        if self.strict_host_key_checking not in {"yes", "accept-new"}:
            raise ConfigError(
                "ssh.strict_host_key_checking must be 'yes' or 'accept-new' "
                "('no' is intentionally unsupported)"
            )
        if not 1 <= self.connect_timeout_s <= 120:
            raise ConfigError("ssh.connect_timeout_s must be 1..120")
        if not 1 <= self.command_timeout_s <= 600:
            raise ConfigError("ssh.command_timeout_s must be 1..600")


@dataclass(slots=True)
class QEMUConfig:
    enabled: bool = False
    argv: list[str] = field(default_factory=list)
    stop_argv: list[str] = field(default_factory=list)
    working_dir: str = ""
    pid_file: str = ""
    readiness_timeout_s: int = 120
    readiness_interval_s: float = 2.0

    def validate(self) -> None:
        if self.enabled and not self.argv:
            raise ConfigError(
                "qemu.enabled is true but qemu.argv is empty. Provide the full "
                "QEMU argument list, or use mkqnximage and leave qemu disabled."
            )
        for label, argv in (("qemu.argv", self.argv), ("qemu.stop_argv", self.stop_argv)):
            for token in argv:
                if not isinstance(token, str) or not token or "\x00" in token:
                    raise ConfigError(f"{label} contains an invalid argument")
        if not 5 <= self.readiness_timeout_s <= 900:
            raise ConfigError("qemu.readiness_timeout_s must be 5..900")
        if not 0.2 <= self.readiness_interval_s <= 30:
            raise ConfigError("qemu.readiness_interval_s must be 0.2..30")


@dataclass(slots=True)
class BuildConfig:
    enabled: bool = True
    compiler: str = "qcc"
    target: str = "gcc_ntox86_64"
    qnx_host: str = ""
    qnx_target: str = ""
    source: str = ""
    remote_dir: str = "/tmp/qnx-doctor"
    binary_name: str = "hello_qnx"
    run_timeout_s: int = 20

    def validate(self) -> None:
        if not _TARGET_RE.fullmatch(self.target):
            raise ConfigError(f"build.target is invalid: {self.target!r}")
        if not re.fullmatch(r"[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*", self.compiler):
            if not (Path(self.compiler).is_absolute() and not any(c in self.compiler for c in "\x00;&|`$")):
                raise ConfigError(f"build.compiler is invalid: {self.compiler!r}")
        if not _REMOTE_DIR_RE.fullmatch(self.remote_dir) or ".." in self.remote_dir:
            raise ConfigError("build.remote_dir must be a safe absolute POSIX path")
        if not re.fullmatch(r"[A-Za-z0-9._-]+", self.binary_name):
            raise ConfigError("build.binary_name must be a simple file name")
        if not 1 <= self.run_timeout_s <= 300:
            raise ConfigError("build.run_timeout_s must be 1..300")
        for label, value in (("qnx_host", self.qnx_host), ("qnx_target", self.qnx_target)):
            if value and ("\x00" in value or "\n" in value):
                raise ConfigError(f"build.{label} contains invalid characters")


@dataclass(slots=True)
class AIConfig:
    enabled: bool = False
    base_url: str = ""
    model: str = ""
    timeout_s: int = 45
    max_log_lines: int = 60

    def validate(self) -> None:
        if not 5 <= self.timeout_s <= 300:
            raise ConfigError("ai.timeout_s must be 5..300")
        if not 0 <= self.max_log_lines <= 500:
            raise ConfigError("ai.max_log_lines must be 0..500")
        if self.base_url and not self.base_url.startswith(("https://", "http://")):
            raise ConfigError("ai.base_url must start with https:// (or http:// for a local test server)")


@dataclass(slots=True)
class Thresholds:
    memory_warning_percent: float = 85.0
    memory_critical_percent: float = 95.0
    disk_warning_percent: float = 85.0
    disk_critical_percent: float = 95.0
    max_processes: int = 500
    max_threads_per_process: int = 250

    def validate(self) -> None:
        for name in (
            "memory_warning_percent",
            "memory_critical_percent",
            "disk_warning_percent",
            "disk_critical_percent",
        ):
            value = getattr(self, name)
            if not 1 <= value <= 100:
                raise ConfigError(f"thresholds.{name} must be 1..100")
        if self.max_processes < 1 or self.max_threads_per_process < 1:
            raise ConfigError("process/thread thresholds must be positive")


@dataclass(slots=True)
class OutputConfig:
    directory: str = "qnx-doctor-runs"


@dataclass(slots=True)
class Config:
    ssh: SSHConfig = field(default_factory=SSHConfig)
    qemu: QEMUConfig = field(default_factory=QEMUConfig)
    build: BuildConfig = field(default_factory=BuildConfig)
    ai: AIConfig = field(default_factory=AIConfig)
    thresholds: Thresholds = field(default_factory=Thresholds)
    output: OutputConfig = field(default_factory=OutputConfig)

    def validate(self) -> None:
        self.ssh.validate()
        self.qemu.validate()
        self.build.validate()
        self.ai.validate()
        self.thresholds.validate()
        if not self.output.directory or "\x00" in self.output.directory:
            raise ConfigError("output.directory is invalid")

    def safe_summary(self) -> dict[str, Any]:
        """Configuration safe to write into a report (no secrets)."""
        return {
            "ssh": {
                "host": self.ssh.host,
                "port": self.ssh.port,
                "user": self.ssh.user,
                "identity_file_configured": bool(self.ssh.identity_file),
                "known_hosts_configured": bool(self.ssh.known_hosts),
                "strict_host_key_checking": self.ssh.strict_host_key_checking,
            },
            "qemu": {
                "enabled": self.qemu.enabled,
                "argv_configured": bool(self.qemu.argv),
                "readiness_timeout_s": self.qemu.readiness_timeout_s,
            },
            "build": {
                "enabled": self.build.enabled,
                "compiler": self.build.compiler,
                "target": self.build.target,
                "qnx_host_configured": bool(self.build.qnx_host),
                "qnx_target_configured": bool(self.build.qnx_target),
                "remote_dir": self.build.remote_dir,
            },
            "ai": {
                "enabled": self.ai.enabled,
                "model": self.ai.model or os.environ.get("QNX_DOCTOR_AI_MODEL", ""),
                "base_url_configured": bool(
                    self.ai.base_url or os.environ.get("QNX_DOCTOR_AI_BASE_URL")
                ),
            },
            "thresholds": {
                "memory_warning_percent": self.thresholds.memory_warning_percent,
                "memory_critical_percent": self.thresholds.memory_critical_percent,
                "disk_warning_percent": self.thresholds.disk_warning_percent,
                "disk_critical_percent": self.thresholds.disk_critical_percent,
                "max_processes": self.thresholds.max_processes,
                "max_threads_per_process": self.thresholds.max_threads_per_process,
            },
        }


def _section(data: dict[str, Any], name: str) -> dict[str, Any]:
    value = data.get(name, {})
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"[{name}] must be a table")
    return value


def _assign(obj: Any, table: dict[str, Any], names: tuple[str, ...]) -> None:
    for name in names:
        if name in table:
            setattr(obj, name, table[name])


def load_config(path: str | Path | None = None) -> Config:
    """Load config from path, QNX_DOCTOR_CONFIG, or ./qnx-doctor.toml."""
    if path is None:
        path = os.environ.get("QNX_DOCTOR_CONFIG", "qnx-doctor.toml")
    config_path = Path(path).expanduser()
    if not config_path.is_file():
        raise ConfigError(
            f"config file not found: {config_path}. Run `qnx-doctor init-config` first."
        )
    try:
        with config_path.open("rb") as handle:
            data = tomllib.load(handle)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"invalid TOML in {config_path}: {exc}") from exc

    cfg = Config()
    ssh = _section(data, "ssh")
    qemu = _section(data, "qemu")
    build = _section(data, "build")
    ai = _section(data, "ai")
    thresholds = _section(data, "thresholds")
    output = _section(data, "output")

    _assign(
        cfg.ssh,
        ssh,
        (
            "host",
            "port",
            "user",
            "identity_file",
            "known_hosts",
            "connect_timeout_s",
            "command_timeout_s",
            "strict_host_key_checking",
        ),
    )
    _assign(
        cfg.qemu,
        qemu,
        (
            "enabled",
            "argv",
            "stop_argv",
            "working_dir",
            "pid_file",
            "readiness_timeout_s",
            "readiness_interval_s",
        ),
    )
    _assign(
        cfg.build,
        build,
        (
            "enabled",
            "compiler",
            "target",
            "qnx_host",
            "qnx_target",
            "source",
            "remote_dir",
            "binary_name",
            "run_timeout_s",
        ),
    )
    _assign(cfg.ai, ai, ("enabled", "base_url", "model", "timeout_s", "max_log_lines"))
    _assign(
        cfg.thresholds,
        thresholds,
        (
            "memory_warning_percent",
            "memory_critical_percent",
            "disk_warning_percent",
            "disk_critical_percent",
            "max_processes",
            "max_threads_per_process",
        ),
    )
    _assign(cfg.output, output, ("directory",))

    if isinstance(cfg.qemu.argv, str) or isinstance(cfg.qemu.stop_argv, str):
        raise ConfigError("qemu.argv and qemu.stop_argv must be arrays of strings")
    cfg.qemu.argv = list(cfg.qemu.argv)
    cfg.qemu.stop_argv = list(cfg.qemu.stop_argv)
    cfg.validate()
    return cfg


EXAMPLE_CONFIG = """# QNX Doctor configuration.
# Every value below is a PLACEHOLDER. Confirm it against your QNX SDP 8.0
# installation and the official QNX documentation before running.
#
# Read-only diagnostics use pidin, slog2info (the QNX 8.0 logging utility),
# uname, uptime, memory, and df. There is no option for arbitrary remote commands.

[ssh]
host = "192.168.56.10"  # TODO: QNX guest address (QNX quickstart: mkqnximage --getip)
port = 22
user = "qnxuser"        # TODO: user that exists in your QNX image
identity_file = ""      # TODO: private key path; empty uses ssh-agent/default keys
known_hosts = ""        # optional: dedicated known_hosts file
connect_timeout_s = 10
command_timeout_s = 30
strict_host_key_checking = "accept-new"  # use "yes" with known_hosts for strict pinning

[qemu]
# QNX Doctor can start a user-configured QEMU process, but the QNX quickstart
# uses mkqnximage. Prefer that documented path; see README.md.
enabled = false
argv = []              # full argument list, e.g. ["qemu-system-x86_64", "-m", "1024", ...]
stop_argv = []         # optional graceful-stop command; empty terminates the child
working_dir = ""
pid_file = ""
readiness_timeout_s = 120
readiness_interval_s = 2.0

[build]
# Cross-compile the bundled QNX C test with qcc, copy it with scp, run it over SSH.
enabled = true
compiler = "qcc"
target = "gcc_ntox86_64"  # qcc default target on QNX SDP 8.0; passed as -V<target>
qnx_host = ""            # optional; otherwise inherit QNX_HOST from qnxsdp-env
qnx_target = ""          # optional; otherwise inherit QNX_TARGET from qnxsdp-env
source = ""             # optional; defaults to the bundled hello_qnx.c
remote_dir = "/tmp/qnx-doctor"
binary_name = "hello_qnx"
run_timeout_s = 20

[ai]
# API key is read ONLY from QNX_DOCTOR_AI_API_KEY, never from this file.
enabled = false
base_url = ""  # or QNX_DOCTOR_AI_BASE_URL, e.g. https://api.openai.com/v1
model = ""     # or QNX_DOCTOR_AI_MODEL, e.g. gpt-4o-mini
timeout_s = 45
max_log_lines = 60

[output]
directory = "qnx-doctor-runs"

[thresholds]
memory_warning_percent = 85
memory_critical_percent = 95
disk_warning_percent = 85
disk_critical_percent = 95
max_processes = 500
max_threads_per_process = 250
"""


def write_example_config(path: str | Path, *, force: bool = False) -> Path:
    destination = Path(path)
    if destination.exists() and not force:
        raise ConfigError(f"{destination} already exists (use --force to overwrite)")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(EXAMPLE_CONFIG, encoding="utf-8")
    return destination