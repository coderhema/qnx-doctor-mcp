# QNX Doctor — 3-minute demo video script

**Target length:** 2:45–2:55. **Format:** public YouTube video, screen recording with voiceover. Show the real QNX 8.0 guest and real commands. Do not use `simulate` as the main proof.

## Before recording

- Complete [EVIDENCE.md](../EVIDENCE.md) and run the real pipeline once.
- Use a clean evidence directory and a readable terminal font.
- Have the QNX guest visible (QEMU/VM console or `mkqnximage --run` window).
- Do not show `QNX_DOCTOR_AI_API_KEY`, private keys, or personal information.
- If AI is unavailable, say the local deterministic analyzer is explaining the evidence.

## Shot list

### 0:00–0:20 — Problem and category

**Visual:** Title slide, then the project tree.

**Voiceover:**

> "QNX Doctor is a Model Context Protocol server for QNX 8.0 in the Developer Tooling category. It gives an AI assistant safe, read-only diagnostic tools over SSH, captures real evidence, and can build and run a small QNX test program after explicit approval. It never runs fixes automatically."

### 0:20–0:45 — Real QNX 8.0 environment

**Visual:** QNX SDP shell, `qcc --version`, guest console, `mkqnximage --getip` or your documented launch.

**Voiceover:**

> "This is QNX SDP 8.0 on [Windows/Linux]. The guest is QNX 8.0 launched with [mkqnximage / your confirmed QEMU command]. The address comes from mkqnximage --getip [or your port-forwarding setup]."

**On-screen evidence:** host OS, `qcc --version`, QNX 8.0 `uname -a`, guest IP.

### 0:45–1:20 — Read-only collection

**Visual:** In Claude Desktop or VS Code, ask: "Run a full read-only QNX diagnosis." Show the MCP tool call `qnx_diagnose` and its result. Keep the client and tool name visible. Show the raw evidence directory filling with `uname`, `pidin`, and `slog2info` output.

**Voiceover:**

> "The tool uses a fixed read-only command list—no arbitrary remote commands and no shell interpolation. It captures pidin, QNX 8.0's slog2info, memory, filesystem, and uptime output, preserving raw stdout and stderr before analysis."

### 1:20–1:50 — Real qcc build and run

**Visual:** Zoom into `report.json` → `build_test`, the qcc argv, and the guest output. Show `build/hello_qnx`.

**Voiceover:**

> "With my explicit approval, the optional qnx_build_and_run tool uses qcc to cross-compile this QNX-specific C probe for gcc_ntox86_64. It copies the probe with scp, runs it over SSH, and checks this marker: QNX_DOCTOR_HELLO_OK. The compile command and output are in the report."

**Required on screen:** `-Vgcc_ntox86_64`, `QNX_DOCTOR_HELLO_OK`, exit code 0.

### 1:50–2:25 — Findings in plain English

**Visual:** Show `report.json` findings and the terminal summary. Optionally show the AI/local explanation.

**Voiceover:**

> "The deterministic analyzer found [real finding]. The raw evidence is [file], and the cautious next step is [suggestion]. The AI explanation—if enabled—only sees a bounded, redacted summary. It is advisory text; QNX Doctor never executes it. If the AI endpoint is unavailable, the local analyzer still works."

If no problem is present:

> "This guest has no warning or critical finding in the captured data. That is not a guarantee of health; the tool says what was parsed and preserves what it could not parse."

### 2:25–2:45 — Evidence and close

**Visual:** `EVIDENCE.md`, timestamped directory, public repo, MIT license.

**Voiceover:**

> "Every MCP tool call leaves timestamped raw evidence, and the approved build leaves the QNX binary and JSON report. The repository is public under MIT, with MCP tests using clearly labeled simulated fixtures and a template for replacing them with these real captures. QNX Doctor: safe tools, evidence first, human in control."

## Final checks

- [ ] Runtime is under 3:00 (verify the rendered video, not just the script).
- [ ] QNX 8.0 is named and visible.
- [ ] Real `uname`, `pidin`, `slog2info`, qcc build, and remote run are shown.
- [ ] Simulated fixtures are not presented as proof.
- [ ] No secrets or private host details are visible.
- [ ] YouTube visibility is **Public**, not unlisted/private.
- [ ] Video URL is added to Devpost and the repository README.