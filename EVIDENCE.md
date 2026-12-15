# QNX Doctor — Evidence Log

> **TEMPLATE — NOT YET REAL QNX EVIDENCE.** Replace every placeholder below with information from your own QNX SDP 8.0 host and QNX 8.0 guest. Do not delete the honesty labels until the replacement is complete. Never submit simulated output as proof of QNX execution.

## 1. Run identity

| Field | Value to fill in |
|---|---|
| Date/time (UTC) | `TODO` |
| Submitter | `TODO` |
| Host OS and CPU | `TODO` (Windows/Linux x86; macOS is not a supported SDP 8.0 host) |
| QNX SDP version | `TODO` (must be 8.0) |
| `qcc --version` output | `TODO` |
| qcc target | `gcc_ntox86_64` (or explain your confirmed target) |
| QNX image / build identifier | `TODO` |
| Guest launch method | `TODO` (`mkqnximage --type=vmware` + `--run`, or documented QEMU argv) |
| Guest address source | `TODO` (`mkqnximage --getip`, DHCP lease, or port forwarding) |
| SSH user | `TODO` |
| Evidence directory | `qnx-doctor-evidence/YYYYMMDDTHHMMSSZ/` (or `QNX_DOCTOR_EVIDENCE_DIR`) |
| MCP client used | `TODO` (Claude Desktop / VS Code / other) |
| Repository commit | `TODO` |

## 2. Environment setup proof

Record commands and actual output. Redact IP addresses/keys if needed, but do not alter command results.

```text
$ source /path/to/qnxsdp-env.sh        # Linux; or qnxsdp-env.bat on Windows
$ qcc --version
TODO

$ mkqnximage --getip
TODO

$ ssh -o BatchMode=yes <user>@<guest> uname -a
TODO
```

Attach or link:

- [ ] Screenshot/terminal capture of QNX SDP 8.0 environment and `qcc --version`.
- [ ] Screenshot/terminal capture of the QNX guest booting or `mkqnximage --run`.
- [ ] This repository's public URL with MIT license visible.

## 3. Fixed read-only diagnostic evidence

Capture these through the MCP tools (`qnx_system_info`, `qnx_processes`, `qnx_logs`, `qnx_memory`, or the aggregate `qnx_diagnose`, which includes filesystem usage). Record the MCP client and tool calls used. Copy the real files from the run's `raw/` directory into the final repository evidence area (for example `evidence/real-qnx8-YYYYMMDD/`), or link to a release artifact. Keep the originals unchanged.

| Evidence | Source command | Real capture checklist |
|---|---|---|
| Kernel/QNX version | `uname -a` | [ ] contains `QNX` and version `8.0` |
| Uptime | `uptime` | [ ] captured |
| Processes/threads | `pidin` | [ ] captured, non-empty |
| Memory | `pidin mem` | [ ] captured or raw output explains unavailable parser |
| Memory fallback | `free -k` | [ ] captured if present |
| Filesystems | `df -h` | [ ] captured |
| System log | `slog2info` | [ ] captured; QNX 8.0 utility name is correct |
| stderr per command | `raw/*.stderr.txt` | [ ] retained even when empty |
| Report | `report.json` | [ ] `simulated_evidence` is `false` |
| Transcript | `run.log` | [ ] no secrets |

**Do not rename `slog2info` to `sloginfo`.** Do not hand-edit stdout to create findings.

## 4. qcc build/run proof

Call the MCP tool `qnx_build_and_run` only after explicitly approving it in your MCP client, with `user_approved=true`. Copy the real values from `report.json` → `build_test`:

```json
{
  "attempted": true,
  "compiled": true,
  "ran": true,
  "passed": true,
  "target": "gcc_ntox86_64",
  "qcc_version": "TODO",
  "compile_argv": ["qcc", "-Vgcc_ntox86_64", "-O2", "-Wall", "-Wextra", "-o", "...", "samples/hello_qnx.c"],
  "run_exit_code": 0,
  "stdout": "TODO: must include QNX_DOCTOR_HELLO_OK",
  "stderr": "TODO"
}
```

Required artifacts:

- [ ] `samples/hello_qnx.c` shows QNX headers `<sys/neutrino.h>` / `<sys/syspage.h>`.
- [ ] `build/hello_qnx` is the QNX executable produced by qcc for the guest.
- [ ] `build_test.stdout` contains `QNX_DOCTOR_HELLO_OK`.
- [ ] `build_test.run_exit_code` is `0`.
- [ ] `build_test.qcc_version` is non-empty.
- [ ] The same binary is visible in the video being copied/run on the QNX 8.0 guest.

## 5. Findings to explain in the demo

Fill this from the real `report.json`. If the guest is healthy, say so; do not manufacture a fault.

| Finding ID | Severity | Evidence file/line | Plain-English explanation | Cautious human next step |
|---|---|---|---|---|
| `TODO` | `TODO` | `TODO` | `TODO` | `TODO` |
| `TODO` | `TODO` | `TODO` | `TODO` | `TODO` |

If you intentionally demonstrate a safe test fault (for example a test process with a known issue), document exactly how it was created and cleaned up. Never use a real production system or destructive action for the demo.

## 6. AI explanation provenance

- AI enabled for final run? `TODO yes/no`
- Provider/base URL (not the key): `TODO`
- Model: `TODO`
- If AI was used, confirm the report's AI text is advisory and matches the raw evidence.
- If AI was not used, the deterministic `local_summary` is the explanation.
- Confirm `QNX_DOCTOR_AI_API_KEY` does not appear in `report.json`, `run.log`, shell history shown in the video, screenshots, or the repository.

## 7. Simulated material that must remain labeled

These repository files are **simulated** and may be shown only as a software test:

- `tests/fixtures/simulated_qnx8/*`
- Any `qnx-doctor-runs/*-simulated/` directory
- Any `demo-runs/*-simulated/` directory
- Unit tests that derive expectations from simulated output

Before final submission, add a real fixture directory such as `tests/fixtures/qnx8-captured-YYYYMMDD/` with a provenance note, and run the parser tests against those real captures too. Keep simulated fixtures for CI; do not relabel them.

## 8. Final honesty check

- [ ] No sentence in README, Devpost text, or video claims QNX execution before a real run exists.
- [ ] Every `*-simulated` directory is excluded from the "proof" section of the submission.
- [ ] `report.json` for the demo run has `"simulated_evidence": false`.
- [ ] Raw `uname`, `pidin`, `slog2info`, and qcc build/run output are from the same run directory.
- [ ] The video shows the QNX guest and the command being run; it is public and under 3:00.
- [ ] The repository is public and GitHub detects the MIT license.
- [ ] The Devpost text description names QNX 8.0, host OS, target/QEMU path, and toolchain.