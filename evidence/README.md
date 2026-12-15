# Real QNX 8.0 Evidence

**No real QNX evidence has been captured yet.** Do not treat test fixtures as proof.

Add your genuine capture to this directory before submission, then update
[../EVIDENCE.md](../EVIDENCE.md). The final repository should contain or link
to the following from one real QNX 8.0 run:

- `uname -a` output showing QNX 8.0.
- `qcc --version` from QNX SDP 8.0 and the `qcc -Vgcc_ntox86_64` compile output.
- The MCP `qnx_diagnose` result and `report.json` with `simulated_evidence: false`.
- Raw `pidin`, `slog2info`, `pidin mem`, and `df -h` output.
- Approved `qnx_build_and_run` output showing the binary ran on the guest and printed `QNX_DOCTOR_HELLO_OK`.
- Terminal screenshots or recording that make the host, QNX guest, and commands identifiable.

Use the MCP client to call `qnx_diagnose`, then `qnx_build_and_run` with
`user_approved=true`. Copy the resulting run directory here, removing any
credentials, private keys, or other sensitive information without changing
the command output. Never copy `tests/fixtures/simulated_qnx8/` into this
directory as evidence.
