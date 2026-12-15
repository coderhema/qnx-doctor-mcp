"""MCP tool/resource tests using the explicitly SIMULATED fixture."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from qnx_doctor.mcp_server import ServerContext, create_server

FIXTURES = Path(__file__).parent / "fixtures" / "simulated_qnx8"
EXPECTED_TOOLS = {
    "qnx_system_info",
    "qnx_processes",
    "qnx_logs",
    "qnx_memory",
    "qnx_diagnose",
    "qnx_build_and_run",
}


def call(server, name: str, arguments: dict | None = None) -> dict:
    """Call a tool and return its structured dict.

    FastMCP's public ``call_tool`` returns (content, structured) when a
    structured result exists; direct Tool.run(convert_result=False) returns
    the same structured dict without TextContent wrapping.
    """

    async def invoke() -> dict:
        tool = server._tool_manager.get_tool(name)
        return await tool.run(arguments or {}, convert_result=False)

    return asyncio.run(invoke())


class MCPServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.server = create_server(
            ServerContext(fixture_dir=FIXTURES, evidence_dir=self.tmp.name)
        )

    def test_tool_listing_has_names_schemas_and_safety_annotations(self) -> None:
        tools = asyncio.run(self.server.list_tools())
        by_name = {tool.name: tool for tool in tools}
        self.assertEqual(set(by_name), EXPECTED_TOOLS)
        for name, tool in by_name.items():
            self.assertTrue(tool.description, name)
            self.assertIn("properties", tool.inputSchema)
            self.assertIsNotNone(tool.annotations)
        self.assertTrue(by_name["qnx_diagnose"].annotations.readOnlyHint)
        self.assertTrue(by_name["qnx_processes"].annotations.readOnlyHint)
        self.assertFalse(by_name["qnx_build_and_run"].annotations.readOnlyHint)
        self.assertIn(
            "user_approved",
            by_name["qnx_build_and_run"].inputSchema["properties"],
        )
        self.assertIn("limit", by_name["qnx_processes"].inputSchema["properties"])
        self.assertIn("contains", by_name["qnx_logs"].inputSchema["properties"])

    def test_system_info_simulated_is_labeled(self) -> None:
        result = call(self.server, "qnx_system_info")
        self.assertTrue(result["simulated_evidence"])
        self.assertIn("QNX", result["qnx_version"])
        self.assertIn("up", result["uptime"])
        self.assertIn("NOT captured", result["notice"])
        self.assertTrue(Path(result["report"]).is_file())
        self.assertIn("qnx://evidence/", result["report_uri"])

    def test_processes_limit_and_raw_evidence(self) -> None:
        result = call(self.server, "qnx_processes", {"limit": 3})
        self.assertEqual(result["process_count"], 7)
        self.assertEqual(result["returned"], 3)
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["processes"]), 3)
        raw = Path(result["evidence_dir"]) / "raw" / "pidin.stdout.txt"
        self.assertTrue(raw.is_file())

    def test_logs_filter(self) -> None:
        all_logs = call(self.server, "qnx_logs", {"limit": 100})
        self.assertEqual(all_logs["entry_count"], 5)
        filtered = call(
            self.server, "qnx_logs", {"limit": 100, "contains": "segmentation"}
        )
        self.assertEqual(filtered["entry_count"], 1)
        self.assertIn("segmentation", filtered["entries"][0]["message"])

    def test_memory_and_filesystems_in_diagnosis(self) -> None:
        memory = call(self.server, "qnx_memory")
        self.assertAlmostEqual(memory["memory"]["used_percent"], 87.5)
        diagnosis = call(self.server, "qnx_diagnose")
        self.assertEqual(len(diagnosis["filesystems"]), 3)
        var = [fs for fs in diagnosis["filesystems"] if fs["mount"] == "/var"]
        self.assertEqual(var[0]["use_percent"], 94.0)

    def test_diagnose_aggregate_and_report(self) -> None:
        result = call(self.server, "qnx_diagnose")
        self.assertEqual(result["process_count"], 7)
        self.assertEqual(result["log_entries_parsed"], 5)
        self.assertGreaterEqual(result["findings_summary"]["critical"], 1)
        report = json.loads(Path(result["report"]).read_text(encoding="utf-8"))
        self.assertTrue(report["simulated_evidence"])
        self.assertIn("NOT captured", report["notice"])
        self.assertFalse(report["safety"]["auto_execute_fixes"])
        self.assertFalse(report["safety"]["shell"])

    def test_build_requires_explicit_approval(self) -> None:
        result = call(self.server, "qnx_build_and_run", {"user_approved": False})
        self.assertFalse(result["ok"])
        self.assertIn("explicit user approval", result["error"])
        simulated = call(self.server, "qnx_build_and_run", {"user_approved": True})
        self.assertFalse(simulated["ok"])
        self.assertIn("never compiles", simulated["error"])

    def test_no_filesystem_tool_in_scoped_surface(self) -> None:
        tools = asyncio.run(self.server.list_tools())
        self.assertNotIn("qnx_filesystems", {tool.name for tool in tools})
        self.assertNotIn("qnx_connect", {tool.name for tool in tools})

    def test_resources_index_and_report(self) -> None:
        result = call(self.server, "qnx_diagnose")
        run_id = Path(result["evidence_dir"]).name
        resources = asyncio.run(self.server.list_resources())
        self.assertIn("qnx://server/info", {str(r.uri) for r in resources})
        index = json.loads(
            asyncio.run(self.server.read_resource("qnx://evidence"))[0].content
        )
        self.assertTrue(index["runs"])
        report = json.loads(
            asyncio.run(
                self.server.read_resource(f"qnx://evidence/{run_id}/report")
            )[0].content
        )
        self.assertTrue(report["simulated_evidence"])
        raw = asyncio.run(
            self.server.read_resource(f"qnx://evidence/{run_id}/raw/uname.stdout.txt")
        )[0].content
        self.assertIn("QNX", raw)

    def test_resource_rejects_path_traversal(self) -> None:
        result = call(self.server, "qnx_diagnose")
        run_id = Path(result["evidence_dir"]).name
        text = asyncio.run(
            self.server.read_resource(f"qnx://evidence/{run_id}/raw/..%2F..%2Fsecret")
        )[0].content
        self.assertIn("not found", text)

    def test_invalid_limits(self) -> None:
        self.assertFalse(call(self.server, "qnx_processes", {"limit": 0})["ok"])
        self.assertFalse(call(self.server, "qnx_logs", {"limit": 501})["ok"])