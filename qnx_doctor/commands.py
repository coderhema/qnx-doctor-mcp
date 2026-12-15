"""The fixed, read-only command set used during diagnosis.

There is intentionally no configuration option for arbitrary remote shell
commands. Adding a command requires a code change and review.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_SAFE_TOKEN = re.compile(r"^[A-Za-z0-9_./:+=,@%^-]+$")


@dataclass(frozen=True, slots=True)
class CommandSpec:
    name: str
    argv: tuple[str, ...]
    description: str
    required: bool = False
    timeout_s: int = 30


READ_ONLY_COMMANDS: tuple[CommandSpec, ...] = (
    CommandSpec("uname", ("uname", "-a"), "Kernel and QNX version", required=True),
    CommandSpec("uptime", ("uptime",), "Uptime and load average"),
    CommandSpec("pidin", ("pidin",), "QNX process/thread list", required=True),
    CommandSpec("pidin_mem", ("pidin", "mem"), "QNX memory summary"),
    CommandSpec("free", ("free", "-k"), "Memory summary fallback (if present)"),
    CommandSpec("df", ("df", "-h"), "Filesystem usage"),
    CommandSpec(
        "slog2info",
        ("slog2info",),
        "QNX 8.0 system log (slog2info, not the older sloginfo name)",
        timeout_s=45,
    ),
)

UNAME_SPEC = READ_ONLY_COMMANDS[0]


def validate_fixed_argv(argv: tuple[str, ...] | list[str]) -> None:
    """Reject shell metacharacters in the fixed command set."""
    if not argv:
        raise ValueError("command argv must not be empty")
    for token in argv:
        if not _SAFE_TOKEN.fullmatch(token):
            raise ValueError(f"unsafe command token: {token!r}")


for _spec in READ_ONLY_COMMANDS:
    validate_fixed_argv(_spec.argv)