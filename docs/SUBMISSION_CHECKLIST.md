# QNX Hackathon submission checklist

Source of requirements: [QNX hackathon official rules](https://qnx.devpost.com/rules). Re-check the live rules before submitting; this checklist is a convenience, not a replacement.

## Hard requirements

- [ ] **Deadline:** submit by **December 15, 2026, 2:00 PM EST**. Do not wait until the final hour.
- [ ] **Target:** project runs on or targets **QNX 8.0**, or is a host tool supporting QNX 8.0. QNX Doctor is the latter.
- [ ] **Genuine QNX use:** real QNX 8.0 guest diagnostics and qcc build/run are demonstrated. Simulated fixtures alone are not enough.
- [ ] **Public repository:** repository is public and includes the MIT `LICENSE` at the root; GitHub shows a detectable license.
- [ ] **Text description:** Devpost describes the problem, architecture, QNX 8.0 target, host OS, QEMU/mkqnximage path, qcc toolchain, safety model, and evidence.
- [ ] **Video:** public YouTube video, **under 3 minutes**, showing the functioning project on/with QNX 8.0.
- [ ] **Category:** Developer Tooling & Host Tools.

## Evidence package

- [ ] `EVIDENCE.md` is fully completed with real values.
- [ ] Real run directory has `raw/`, `build/`, `report.json`, and `run.log`.
- [ ] `report.json` says `"simulated_evidence": false`.
- [ ] `uname -a` shows QNX 8.0; `pidin` and `slog2info` outputs are present.
- [ ] `build_test.compiled`, `.ran`, and `.passed` are true; `qcc_version` and compile argv are recorded.
- [ ] Remote probe stdout includes `QNX_DOCTOR_HELLO_OK`.
- [ ] Any simulated output is labeled and excluded from the proof narrative.
- [ ] No API keys, SSH private keys, personal data, or sensitive hostnames are in the repo/video.

## Devpost text draft

**Inspiration:** QNX systems expose useful truth through tools such as `pidin` and `slog2info`, but interpreting that output takes platform experience. QNX Doctor makes a first pass approachable without hiding the evidence or taking risky action.

**What it does:** A Python 3.11+ Model Context Protocol server gives an AI assistant safe, typed tools for a QNX 8.0 guest. Read-only MCP tools capture a fixed diagnostic set over SSH; an explicitly approved optional tool cross-compiles and runs a QNX-specific C probe with qcc. Every call produces timestamped raw evidence and a JSON report. A deterministic analyzer explains findings. Suggestions are never executed.

**How we built it:** Official MCP Python SDK (FastMCP) over stdio, Python standard library, OpenSSH argument-list subprocesses, QNX SDP 8.0 qcc targeting `gcc_ntox86_64`, `<sys/neutrino.h>`/`<sys/syspage.h>` probe, optional user-configured QEMU or QNX `mkqnximage`, and a testable parser/analyzer/reporting pipeline. MCP resources expose evidence reports and allowlisted raw files.

**QNX 8.0 evidence:** [link to real run directory]. `uname -a`, `pidin`, `slog2info`, qcc compile output, and `QNX_DOCTOR_HELLO_OK` are from the same real run. Simulated fixtures are used only for CI and are explicitly labeled.

**Challenges:** QNX output formats vary by image; parsers are best-effort and preserve raw output. QNX SDP 8.0 does not support macOS hosts, so validation is on Windows/Linux x86. QEMU configuration is user-supplied because QNX's documented quickstart uses `mkqnximage`.

**What's next:** More real QNX 8.0 fixtures across images, additional QNX-specific read-only MCP tools reviewed for safety, historical comparison of evidence bundles, and MCP prompts for guided diagnostics.

## Final review

- [ ] Run `python -m unittest discover -s tests -v` and record the result.
- [ ] Run the real MCP `qnx_diagnose` and approved `qnx_build_and_run` on the recording machine after the last code change.
- [ ] Re-watch the video with sound and verify it is under 3:00 and public.
- [ ] Open the repo in a logged-out/private browser to confirm public visibility and license detection.
- [ ] Confirm all links in Devpost work.
- [ ] Save a local copy of the final submission confirmation and timestamp.