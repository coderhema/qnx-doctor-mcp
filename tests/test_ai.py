"""AI fallback and prompt-safety tests. No network calls."""

from __future__ import annotations

import io
import json
import unittest
from pathlib import Path
from unittest import mock

from qnx_doctor.ai import build_prompt, explain, local_explanation
from qnx_doctor.analyzer import analyze
from qnx_doctor.config import AIConfig, Thresholds
from qnx_doctor.parsers import build_snapshot

FIXTURES = Path(__file__).parent / "fixtures" / "simulated_qnx8"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class AITests(unittest.TestCase):
    def setUp(self) -> None:
        self.snapshot = build_snapshot(
            uname=fixture("uname.stdout.txt"),
            pidin=fixture("pidin.stdout.txt"),
            slog2info=fixture("slog2info.stdout.txt"),
        )
        self.findings = analyze(self.snapshot, Thresholds())

    def test_disabled_ai_returns_without_network(self) -> None:
        result = explain(self.snapshot, self.findings, AIConfig(enabled=False))
        self.assertFalse(result.enabled)
        self.assertFalse(result.attempted)

    def test_missing_key_is_reported_not_raised(self) -> None:
        config = AIConfig(enabled=True, base_url="https://example.invalid/v1", model="m")
        with mock.patch.dict("os.environ", {}, clear=True):
            result = explain(self.snapshot, self.findings, config)
        self.assertTrue(result.enabled)
        self.assertFalse(result.ok)
        self.assertIn("QNX_DOCTOR_AI_API_KEY", result.error or "")

    def test_prompt_is_bounded_and_redacted(self) -> None:
        config = AIConfig(enabled=True, max_log_lines=2)
        prompt = build_prompt(self.snapshot, self.findings, config)
        self.assertIn("qnx_version", prompt)
        self.assertNotIn("sk-abcdefghijklmnop123456", prompt)
        # The log sample is bounded to the last two entries (crash included).
        self.assertIn("segmentation fault", prompt.split('"local_findings"')[0])

    def test_successful_openai_compatible_response(self) -> None:
        config = AIConfig(enabled=True, base_url="https://example.invalid/v1", model="m")
        payload = json.dumps({"choices": [{"message": {"content": "Summary: ok"}}]}).encode()

        class FakeResponse(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(request, timeout):
            self.assertIn("Bearer test-key", request.headers["Authorization"])
            self.assertNotIn("test-key", request.full_url)
            return FakeResponse(payload)

        result = explain(
            self.snapshot, self.findings, config, api_key="test-key", opener=fake_urlopen
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.content, "Summary: ok")

    def test_http_error_falls_back_cleanly(self) -> None:
        import urllib.error

        config = AIConfig(enabled=True, base_url="https://example.invalid/v1", model="m")

        def fake_urlopen(request, timeout):
            raise urllib.error.HTTPError(
                request.full_url, 401, "Unauthorized", {}, io.BytesIO(b"bad key")
            )

        result = explain(
            self.snapshot, self.findings, config, api_key="secret", opener=fake_urlopen
        )
        self.assertFalse(result.ok)
        self.assertIn("401", result.error or "")
        self.assertNotIn("secret", result.error or "")

    def test_local_explanation_mentions_advisory(self) -> None:
        text = local_explanation(self.findings)
        self.assertIn("deterministic fallback", text)
        self.assertIn("never executes fixes", text)
