"""Optional OpenAI-compatible chat-completions explanation.

Privacy/security properties:
- API key comes only from QNX_DOCTOR_AI_API_KEY and is never logged/saved.
- The prompt contains a bounded, redacted snapshot summary, not full raw logs.
- Any failure falls back to the deterministic local analyzer.
- Suggestions are text only; QNX Doctor never executes them.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from .analyzer import summary_counts
from .config import AIConfig
from .models import AIResult, Finding, Snapshot
from .util import redact

SYSTEM_PROMPT = (
    "You are QNX Doctor's cautious diagnostic assistant for QNX 8.0 systems. "
    "Explain findings in plain English. Never claim certainty from weak evidence. "
    "Suggest read-only or low-risk next steps only. Never tell the user to run "
    "destructive commands, and never imply a command was executed. "
    "If the data is simulated or incomplete, say so. Use short headings: "
    "Summary, What the evidence shows, Cautious next steps."
)


def build_prompt(snapshot: Snapshot, findings: list[Finding], config: AIConfig) -> str:
    log_lines = [entry.raw for entry in snapshot.log_entries[-config.max_log_lines :]]
    payload = {
        "qnx_version": snapshot.qnx_version,
        "uptime": snapshot.uptime,
        "process_count": len(snapshot.processes),
        "processes_sample": [p.name for p in snapshot.processes[:40]],
        "memory": snapshot.memory.to_dict() if snapshot.memory else None,
        "filesystems": [f.to_dict() for f in snapshot.filesystems[:20]],
        "log_sample": log_lines,
        "local_findings": [
            {"severity": f.severity.value, "title": f.title, "detail": f.detail} for f in findings
        ],
        "note": (
            "This is a bounded diagnostic summary. Raw evidence may be incomplete. "
            "Do not assume missing data means healthy."
        ),
    }
    return redact(json.dumps(payload, indent=2, ensure_ascii=False))


def explain(
    snapshot: Snapshot,
    findings: list[Finding],
    config: AIConfig,
    *,
    api_key: str | None = None,
    opener: Any = None,
) -> AIResult:
    if not config.enabled:
        return AIResult(enabled=False, model=config.model)

    base_url = (config.base_url or os.environ.get("QNX_DOCTOR_AI_BASE_URL", "")).rstrip("/")
    model = config.model or os.environ.get("QNX_DOCTOR_AI_MODEL", "")
    key = api_key if api_key is not None else os.environ.get("QNX_DOCTOR_AI_API_KEY", "")
    result = AIResult(enabled=True, model=model)

    if not base_url or not model:
        result.error = (
            "AI enabled but base URL/model missing. Set QNX_DOCTOR_AI_BASE_URL and "
            "QNX_DOCTOR_AI_MODEL, or disable ai.enabled."
        )
        return result
    if not key:
        result.error = (
            "AI enabled but QNX_DOCTOR_AI_API_KEY is not set. The key is read only "
            "from the environment and is never written to evidence."
        )
        return result

    result.attempted = True
    body = json.dumps(
        {
            "model": model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_prompt(snapshot, findings, config)},
            ],
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
            "User-Agent": "qnx-doctor/0.1",
        },
    )
    try:
        open_fn = opener or urllib.request.urlopen
        with open_fn(request, timeout=config.timeout_s) as response:
            raw = response.read().decode("utf-8", errors="replace")
        parsed = json.loads(raw)
        content = parsed["choices"][0]["message"][content_key()]
        if not isinstance(content, str) or not content.strip():
            raise ValueError("empty completion")
        result.ok = True
        result.content = redact(content.strip())
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        result.error = redact(f"AI endpoint returned HTTP {exc.code}: {detail or exc.reason}")
    except Exception as exc:
        result.error = redact(f"AI request failed: {type(exc).__name__}: {exc}")
    return result


def content_key() -> str:
    # Kept as a function so tests can monkeypatch unusual response shapes.
    return "content"


def local_explanation(findings: list[Finding]) -> str:
    """Deterministic plain-English summary used when AI is off/fails."""
    counts = summary_counts(findings)
    lines = [
        "QNX Doctor local analysis (deterministic fallback, no AI used).",
        f"Findings: {counts['critical']} critical, {counts['warning']} warning, "
        f"{counts['info']} informational.",
    ]
    important = [f for f in findings if f.severity.value != "info"]
    if important:
        lines.append("Items worth a human look:")
        for finding in important[:8]:
            lines.append(f"- [{finding.severity.value}] {finding.title}: {finding.detail}")
            lines.append(f"  Cautious next step: {finding.suggestion}")
    else:
        lines.append("No warning/critical findings in the parsed data. This is not a clean bill of health.")
    lines.append(
        "Suggestions are advisory only. QNX Doctor never executes fixes; verify on the "
        "guest and against QNX documentation before acting."
    )
    return "\n".join(lines)