# QNX Doctor

**A Model Context Protocol server for safe, evidence-first QNX 8.0 diagnostics**
**Category: Developer Tooling & Host Tools** · **Target: QNX 8.0** · **Python 3.11+** · **MCP stdio**

QNX Doctor is a local **MCP server** that gives an AI assistant carefully scoped tools for a **QNX 8.0** target. It runs fixed read-only commands over SSH (`uname`, `uptime`, `pidin`, `pidin mem`, `free -k`, `df -h`, and QNX 8.0's `slog2info`), saves timestamped raw evidence plus `report.json`, and explains findings in plain English. An optional, explicitly approved tool cross-compiles a small QNX C probe with **qcc**, copies it with `scp`, and runs it on the target.

The server has **no arbitrary remote shell tool**. Suggested fixes are advisory text and are never auto-executed.

> **Evidence status of this repository draft:** everything under `tests/fixtures/simulated_qnx8/` is **simulated**, as is every `*-simulated` run directory. No QNX SDP, QNX guest, QEMU, qcc, or live AI endpoint was available while drafting. Simulated output is not evidence of QNX execution. Replace it with real captures before the hackathon demo; see [EVIDENCE.md](EVIDENCE.md).

## Quick Start

### Build and run against QNX 8.0

- **QNX version:** QNX SDP 8.0; target `gcc_ntox86_64`.
- **Target:** QNX 8.0 guest on QEMU (or other supported QNX target hardware).
- **Toolchain:** QNX SDP 8.0 `qcc -Vgcc_ntox86_64`, OpenSSH `ssh`/`scp`, Python 3.11+.
- **Build:** `python -m pip install .` on the host; the QNX probe is cross-compiled with `qcc`.
- **Run:** configure `qnx-doctor.toml`, add the server to an MCP client, call `qnx_diagnose`, then call `qnx_build_and_run` with `user_approved=true`.
- **Verify:** real output must show `QNX 8.0`, `pidin`, `slog2info`, and `QNX_DOCTOR_HELLO_OK`; see [evidence/](evidence/) and [EVIDENCE.md](EVIDENCE.md).

Full setup details are below. No QNX software, system image, credentials, or license is included.

## Why it fits the QNX hackathon

The [official rules](https://qnx.devpost.com/rules) allow a host tool supporting QNX 8.0, but require genuine QNX 8.0 use—not just a README. QNX Doctor's evidence path is:

1. Real QNX-specific command output captured through MCP tools over SSH (`pidin`, `slog2info`, QNX `uname -a`).
2. A QNX-specific C source file using `<sys/neutrino.h>`, `<sys/syspage.h>`, and `_syspage_ptr`.
3. A `qcc -Vgcc_ntox86_64` cross-compile, `scp` to the guest, and remote execution.
4. Timestamped `raw/` stdout/stderr, `build/` artifacts, `report.json`, and MCP resources that expose those artifacts.

## Architecture

```text
MCP client (Claude Desktop / VS Code / any MCP client)
        │ stdio, JSON-RPC
        ▼
Host PC (Windows or Linux x86; QNX SDP host requirements apply for qcc)
  qnx-doctor-mcp (Python 3.11+, official mcp/FastMCP SDK)
    ├─ qnx_system_info / qnx_processes / qnx_logs / qnx_memory
    ├─ qnx_diagnose (all read-only diagnostics, including filesystems)
    ├─ qnx_build_and_run (requires explicit user_approved=true)
    ├─ local parsers + deterministic analyzer + advisory suggestions
    └─ evidence writer ── raw/ + report.json + run.log
             │                         │
             │ OpenSSH argv, no shell  └─ qnx://evidence resources
             ▼
QNX 8.0 guest (mkqnximage image, user-configured QEMU, or another QNX target)
```

A compatibility CLI remains for local testing and offline analysis, but the **MCP server is the primary interface**. The CLI's `simulate` mode exists to exercise the pipeline with labeled fixture data.

## MCP tools

All tools use the server's configured target; callers cannot provide arbitrary hosts, SSH options, shell command strings, or source code.

| Tool | Safety | Purpose |
|---|---|---|
| `qnx_system_info` | read-only | Read `uname -a` and uptime; confirm the QNX 8.0 target first. |
| `qnx_processes` | read-only | Run `pidin`, parse processes, return a bounded process list. |
| `qnx_logs` | read-only | Run `slog2info`, optionally filter locally by substring. |
| `qnx_memory` | read-only | Capture `pidin mem` and `free -k`, parse memory usage. |
| `qnx_diagnose` | read-only | Complete fixed diagnostic set, including `df -h` filesystem usage; writes raw evidence + `report.json`. No build, no AI. |
| `qnx_build_and_run` | **not read-only; requires `user_approved=true`** | qcc-compile the bundled/configured QNX probe, scp it, and run it on the target. |

MCP tool annotations mark diagnostics as read-only/idempotent. `qnx_build_and_run` is explicitly non-read-only and refuses to proceed without `user_approved=true`.

### MCP resources

| Resource | Contents |
|---|---|
| `qnx://server/info` | Version, safety model, fixed command allowlist, evidence root. |
| `qnx://evidence` | Index of recent local evidence bundles. |
| `qnx://evidence/{run_id}/report` | A run's `report.json`. |
| `qnx://evidence/{run_id}/raw/{name}` | One allowlisted raw stdout/stderr file, bounded in size. |

Resource reads validate run IDs, use a fixed filename allowlist, and enforce path containment under the evidence root.

## Safety properties

- Remote diagnostics are fixed in `qnx_doctor/commands.py`. There is **no arbitrary remote command tool**.
- All subprocesses use argument lists with `shell=False`. SSH uses `BatchMode=yes`; `StrictHostKeyChecking=no` is rejected.
- Tool inputs are bounded: process limit ≤ 200, log limit ≤ 500, log filter ≤ 200 chars, raw excerpts ≤ 12,000 chars, findings ≤ 50.
- The only remote writes are the configured build directory and compiled probe in `qnx_build_and_run`, after explicit approval.
- Tool results pass through best-effort secret redaction before they cross MCP. Raw evidence is also redacted by the existing writer.
- AI/local suggestions are text only. Nothing in `report.json` is auto-executed.
- The server logs to **stderr**; stdout is reserved for the MCP stdio protocol.

## Prerequisites

### Host

- **Windows or Linux x86** for QNX SDP 8.0. **macOS is not a supported QNX SDP 8.0 host.**
- Python **3.11+**.
- OpenSSH client (`ssh`, `scp`) on `PATH`.
- An MCP client such as Claude Desktop or VS Code with MCP support.

### QNX SDP 8.0 and license

1. Request/download QNX SDP 8.0 through official QNX channels (QNX Software Center / your QNX account). A license or entitlement may be required. This repository contains no QNX software, images, or credentials.
2. Install QNX SDP 8.0, including `qcc` and target files. See the [QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/).
3. Open a QNX SDP shell and source the environment:
   - Linux: `. /path/to/qnxsdp-env.sh`
   - Windows: run `qnxsdp-env.bat` from `cmd.exe`
4. Verify `qcc --version`. QNX SDP 8.0 defaults to `gcc_ntox86_64`; QNX Doctor passes `-Vgcc_ntox86_64` explicitly. See the [qcc reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/q/qcc.html).

### QNX 8.0 guest

**Recommended: use QNX's `mkqnximage` quickstart flow.** QNX docs support QEMU as a target, but the official quickstart uses `mkqnximage`, not a hand-written `qemu-system` command:

```sh
mkqnximage --type=vmware
mkqnximage --run
mkqnximage --getip
```

Start the image, confirm SSH manually, and put the address printed by `--getip` in the config. The MCP server does not require ownership of the VM lifecycle.

If you instead launch QEMU yourself, supply your own **confirmed** QEMU command through the optional compatibility CLI/config. Verify the machine, image, networking, and forwarded SSH port against your QNX image and the [QNX 8.0 documentation](https://www.qnx.com/developers/docs/8.0/). QNX Doctor does not invent a QEMU command line.

## Install

From this directory:

```sh
python -m pip install .
```

This installs:

- `qnx-doctor-mcp` — the MCP server (primary).
- `qnx-doctor` — compatibility CLI.

The only runtime dependency is the official [`mcp`](https://pypi.org/project/mcp/) Python SDK (`mcp>=1.30,<2`).

## Configure the target

Create a config template:

```sh
python -m qnx_doctor init-config --path qnx-doctor.toml
```

Edit every placeholder. Important settings:

```toml
[ssh]
host = "192.168.56.10"   # TODO: mkqnximage --getip, or 127.0.0.1 with forwarding
port = 22
user = "qnxuser"         # TODO: user that exists in your QNX image
identity_file = ""       # optional private key; empty uses agent/default keys
known_hosts = ""         # optional dedicated known_hosts file
strict_host_key_checking = "accept-new"  # use "yes" for strict pinning

[build]
enabled = true
compiler = "qcc"
target = "gcc_ntox86_64"
qnx_host = ""            # optional; inherit QNX_HOST from qnxsdp-env otherwise
qnx_target = ""          # optional; inherit QNX_TARGET from qnxsdp-env otherwise
source = ""              # optional; defaults to bundled samples/hello_qnx.c
remote_dir = "/tmp/qnx-doctor"

[output]
directory = "qnx-doctor-evidence"
```

Validate connectivity manually first:

```sh
ssh -o BatchMode=yes qnxuser@192.168.56.10 uname -a
ssh qnxuser@192.168.56.10 pidin
ssh qnxuser@192.168.56.10 slog2info
```

The QNX 8.0 logging utility is **`slog2info`**, not the older `sloginfo` name. Memory output formats vary by image; QNX Doctor preserves raw output and reports a parse warning rather than inventing values.

## MCP client configuration

The server uses **stdio**. Set `QNX_DOCTOR_CONFIG` to the absolute path of your TOML file. Optionally set `QNX_DOCTOR_EVIDENCE_DIR`.

### Claude Desktop

Edit `claude_desktop_config.json` (Claude Desktop → Settings → Developer → Edit Config):

```json
{
  "mcpServers": {
    "qnx-doctor": {
      "command": "qnx-doctor-mcp",
      "args": [],
      "env": {
        "QNX_DOCTOR_CONFIG": "C:\\absolute\\path\\qnx-doctor.toml",
        "QNX_DOCTOR_EVIDENCE_DIR": "C:\\absolute\\path\\qnx-doctor-evidence"
      }
    }
  }
}
```

On Linux use absolute POSIX paths, e.g. `/home/me/qnx-doctor.toml`. If `qnx-doctor-mcp` is not on the client's `PATH`, use the absolute path to the installed executable, or use:

```json
{
  "mcpServers": {
    "qnx-doctor": {
      "command": "python",
      "args": ["-m", "qnx_doctor.mcp_server"],
      "env": {
        "QNX_DOCTOR_CONFIG": "/absolute/path/qnx-doctor.toml"
      }
    }
  }
}
```

Restart Claude Desktop. Ask it to "check my QNX target" (which should call `qnx_system_info`) or "run a full read-only QNX diagnosis."

### VS Code

Add to your user or workspace MCP configuration (`.vscode/mcp.json` for a workspace):

```json
{
  "servers": {
    "qnx-doctor": {
      "type": "stdio",
      "command": "qnx-doctor-mcp",
      "args": [],
      "env": {
        "QNX_DOCTOR_CONFIG": "${workspaceFolder}/qnx-doctor.toml",
        "QNX_DOCTOR_EVIDENCE_DIR": "${workspaceFolder}/qnx-doctor-evidence"
      }
    }
  }
}
```

Then use the MCP tool picker in chat and approve read-only tool calls. For `qnx_build_and_run`, the assistant must ask you before passing `user_approved=true`.

### Simulated demo/test mode

For client integration testing only, set:

```json
"env": {
  "QNX_DOCTOR_SIMULATED_FIXTURE": "/absolute/path/tests/fixtures/simulated_qnx8",
  "QNX_DOCTOR_EVIDENCE_DIR": "/absolute/path/simulated-evidence"
}
```

Every result is then marked `simulated_evidence: true` and says it is not QNX evidence. `qnx_build_and_run` refuses to run in simulated mode.

## Typical MCP conversation

1. `qnx_system_info` → verify QNX 8.0 `uname -a` and uptime.
2. `qnx_processes` with `{"limit": 50}` → inspect `pidin`.
3. `qnx_logs` with `{"limit": 100, "contains": "fault"}` → filter `slog2info`.
4. `qnx_memory` → check memory usage.
5. `qnx_diagnose` → capture everything including filesystems, save a complete evidence bundle, and read `qnx://evidence/{run_id}/report`.
6. Only if you want build proof: ask the assistant to call `qnx_build_and_run` with `{"user_approved": true}`.

### Evidence layout

```text
qnx-doctor-evidence/<UTC timestamp>[-simulated]/
  raw/uname.stdout.txt
  raw/pidin.stdout.txt
  raw/pidin_mem.stdout.txt
  raw/slog2info.stdout.txt
  raw/*.stderr.txt
  build/hello_qnx          # only after approved qnx_build_and_run
  report.json              # simulated_evidence: false only for live capture
  run.log
```

## Optional AI explanation

The MCP tools return deterministic local analysis; they do not require an AI key. The compatibility CLI can additionally request an OpenAI-compatible chat-completions explanation:

```sh
export QNX_DOCTOR_AI_BASE_URL="https://api.openai.com/v1"
export QNX_DOCTOR_AI_MODEL="gpt-4o-mini"
export QNX_DOCTOR_AI_API_KEY="..."
python -m qnx_doctor diagnose --config qnx-doctor.toml
```

Windows `cmd.exe` uses `set VAR=value`. The key is env-only and never serialized. The prompt contains a bounded, redacted diagnostic summary; failures fall back to the deterministic analyzer. The MCP client's own model supplies the conversational explanation of MCP tool results.

## Tests and validation

```sh
python -m compileall -q qnx_doctor tests
python -m unittest discover -s tests -v
```

The suite uses **simulated fixtures only** and covers parsers, analyzer thresholds, report generation/labeling, config safety, redaction, MCP tool/resource listing, MCP calls, build approval refusal, and evidence path traversal rejection. It does **not** prove QNX execution.

## What must be confirmed before a real run

- [ ] QNX SDP 8.0 host is Windows/Linux x86; macOS is not supported.
- [ ] `qcc --version` works after sourcing `qnxsdp-env.sh`/`.bat`; `gcc_ntox86_64` matches your image.
- [ ] The QNX image boots with `mkqnximage --run` (or your confirmed QEMU setup) and is reachable.
- [ ] SSH user/key/host-key policy works non-interactively with `BatchMode=yes`.
- [ ] `pidin`, `pidin mem`, `df -h`, and `slog2info` formats match the parsers; update fixtures from real captures if needed.
- [ ] The guest permits execution in `build.remote_dir` (default `/tmp/qnx-doctor`).
- [ ] You approve the MCP client's tool calls, especially `qnx_build_and_run`.

## Threat model

**Protected assets:** QNX guest integrity, host credentials/SSH keys, MCP client trust, evidence integrity.

**Trust boundaries:** MCP client ↔ local stdio server; host Python process; local OpenSSH/qcc subprocesses; network to guest; guest shell/filesystem.

| Threat | Mitigation |
|---|---|
| Prompt injection leading to arbitrary guest commands | No arbitrary shell tool; fixed command allowlist; bounded typed tool inputs |
| Shell injection through config | Argument-list subprocesses, `shell=False`; strict host/user/path validation |
| Unapproved build/execution | `qnx_build_and_run` requires `user_approved=true`; simulated mode refuses builds |
| Destructive AI advice | Suggestions are text only; never auto-executed |
| Secret leakage through MCP/evidence | Best-effort redaction; env-only AI key; stderr logging; no stdout protocol pollution |
| MITM / wrong guest | `BatchMode=yes`, `accept-new` or `yes`, optional dedicated `known_hosts`; `no` rejected |
| Oversized output/context exhaustion | Per-command timeouts, bounded lists/excerpts/findings, raw evidence retained locally |
| Path traversal through evidence resources | Run-ID validation, fixed filename allowlist, resolved-path containment |
| Misleading evidence | Timestamped raw stdout/stderr, explicit simulated labels, `simulated_evidence` in reports |

**Out of scope:** a compromised host/guest or MCP client, malicious OpenSSH/qcc binaries, forensic-grade tamper-proofing, and AI provider retention. Review evidence before publishing.

## Evidence and hackathon submission

- Complete [EVIDENCE.md](EVIDENCE.md) with real MCP-captured output.
- Follow [docs/SUBMISSION_CHECKLIST.md](docs/SUBMISSION_CHECKLIST.md).
- Rehearse [docs/VIDEO_SCRIPT.md](docs/VIDEO_SCRIPT.md): show an MCP client calling the tools, not just the compatibility CLI.
- Publish the repository publicly with the MIT [LICENSE](LICENSE).
- Submit text, repo URL, and public YouTube demo under 3 minutes before **December 15, 2026, 2:00 PM EST** per the [official rules](https://qnx.devpost.com/rules).

## License

MIT. QNX, QNX SDP, QNX Neutrino, and related marks belong to their respective owners. This project is not affiliated with or endorsed by QNX. QNX software and images are not redistributed here.