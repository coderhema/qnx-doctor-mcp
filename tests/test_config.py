"""Configuration and fixed-command safety tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from qnx_doctor.commands import READ_ONLY_COMMANDS, validate_fixed_argv
from qnx_doctor.config import Config, ConfigError, write_example_config


class CommandSafetyTests(unittest.TestCase):
    def test_fixed_commands_use_qnx_8_logging_name(self) -> None:
        names = {spec.name for spec in READ_ONLY_COMMANDS}
        self.assertIn("slog2info", names)
        self.assertNotIn("sloginfo", names)
        self.assertIn("pidin", names)

    def test_no_shell_metacharacters_in_fixed_commands(self) -> None:
        for spec in READ_ONLY_COMMANDS:
            validate_fixed_argv(spec.argv)

    def test_validator_rejects_shell_operators(self) -> None:
        with self.assertRaises(ValueError):
            validate_fixed_argv(["sh", "-c", "pidin; rm -rf /"])


class ConfigTests(unittest.TestCase):
    def test_example_config_is_written_and_loaded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "qnx-doctor.toml"
            write_example_config(path)
            text = path.read_text(encoding="utf-8")
            self.assertIn("slog2info", text)
            self.assertIn("gcc_ntox86_64", text)
            self.assertIn("mkqnximage", text)
            self.assertIn("QNX_DOCTOR_AI_API_KEY", text)

    def test_unsafe_host_rejected(self) -> None:
        config = Config()
        config.ssh.host = "host; rm -rf /"
        with self.assertRaises(ConfigError):
            config.validate()

    def test_strict_host_key_no_is_rejected(self) -> None:
        config = Config()
        config.ssh.host = "192.168.1.10"
        config.ssh.strict_host_key_checking = "no"
        with self.assertRaises(ConfigError):
            config.validate()

    def test_qemu_enabled_requires_argv(self) -> None:
        config = Config()
        config.ssh.host = "192.168.1.10"
        config.qemu.enabled = True
        with self.assertRaises(ConfigError):
            config.validate()

    def test_remote_dir_traversal_rejected(self) -> None:
        config = Config()
        config.ssh.host = "192.168.1.10"
        config.build.remote_dir = "/tmp/../etc"
        with self.assertRaises(ConfigError):
            config.validate()

    def test_safe_summary_omits_secrets(self) -> None:
        config = Config()
        config.ssh.host = "192.168.1.10"
        config.ssh.identity_file = "C:/keys/qnx"
        summary = config.safe_summary()
        self.assertTrue(summary["ssh"]["identity_file_configured"])
        self.assertNotIn("C:/keys/qnx", str(summary))