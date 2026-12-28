"""MCP protocol test: launch the server over stdio and talk JSON-RPC.

Uses the mcp SDK client (stdio_client + ClientSession) to spawn
``python -m eng_verify.server`` with PYTHONPATH pointed at src/, lists the
tools, and calls convert_quantity. The whole exchange is wrapped in a
timeout so a hung server fails this test instead of hanging the suite.
"""

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXPECTED_TOOLS = {"verify_calculation", "check_equation", "convert_quantity"}


def parse_tool_result(result):
    """Extract the JSON payload from a CallToolResult, tolerantly."""
    structured = getattr(result, "structuredContent", None)
    if isinstance(structured, dict) and structured:
        # Some servers wrap the payload in a single "result" key.
        if set(structured) == {"result"} and isinstance(structured["result"], dict):
            return structured["result"]
        return structured
    for item in getattr(result, "content", []) or []:
        text = getattr(item, "text", None)
        if text:
            return json.loads(text)
    raise AssertionError(f"no parseable payload in tool result: {result!r}")


async def exercise_server():
    env = dict(os.environ)
    src = str(PROJECT_ROOT / "src")
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = src + (os.pathsep + existing if existing else "")
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "eng_verify.server"],
        env=env,
        cwd=str(PROJECT_ROOT),
    )
    async with (
        stdio_client(params) as (read_stream, write_stream),
        ClientSession(read_stream, write_stream) as session,
    ):
        await session.initialize()

        tools_result = await session.list_tools()
        tool_names = {tool.name for tool in tools_result.tools}
        assert tool_names == EXPECTED_TOOLS

        tools = {tool.name: tool for tool in tools_result.tools}
        for tool in tools.values():
            annotations = tool.annotations
            assert annotations is not None, tool
            assert annotations.read_only_hint is True
            assert annotations.destructive_hint is False
            assert annotations.idempotent_hint is True
            assert annotations.open_world_hint is False

        schema_text = json.dumps(tools["verify_calculation"].input_schema)
        assert "abs_max" in schema_text
        assert "safety_factor" in schema_text
        assert "min_required" in schema_text
        assert "tol_pct" in schema_text

        call_result = await session.call_tool(
            "convert_quantity",
            {"value": 100, "from_unit": "degC", "to_unit": "K"},
        )
        assert not getattr(call_result, "isError", False), call_result
        payload = parse_tool_result(call_result)
        assert payload["status"] == "PASS"
        assert payload["value"] == pytest.approx(373.15)

        verify_result = await session.call_tool(
            "verify_calculation",
            {
                "expression": "F * L * c / I",
                "inputs": {
                    "F": "500 N", "L": "600 mm", "c": "15 mm", "I": "45000 mm^4",
                },
                "output_unit": "MPa",
                "claimed_result": "0.1 MPa",
                "bounds": {"max": "250 MPa"},
            },
        )
        assert not getattr(verify_result, "isError", False), verify_result
        payload = parse_tool_result(verify_result)
        assert payload["status"] == "FAIL"
        assert payload["computed"]["value"] == pytest.approx(100.0)

        solve_result = await session.call_tool(
            "check_equation",
            {
                "equation": "R_tot = R1 + R2",
                "variables": {"R_tot": "10 kohm", "R1": "3.3 kohm"},
                "solve_for": "R2",
                "output_unit": "kohm",
            },
        )
        assert not getattr(solve_result, "isError", False), solve_result
        payload = parse_tool_result(solve_result)
        assert payload["status"] == "PASS", payload
        assert payload["numeric_solutions"][0]["value"] == pytest.approx(6.7)

        for arguments in (
            {"expression": "x", "inputs": {"x": True}},
            {
                "expression": "x",
                "inputs": {"x": "1 m"},
                "output_unit": "m",
                "claimed_result": True,
            },
        ):
            bool_result = await session.call_tool("verify_calculation", arguments)
            if getattr(bool_result, "is_error", False):
                continue
            payload = parse_tool_result(bool_result)
            assert payload["status"] == "ERROR", payload


def test_mcp_server_stdio_round_trip():
    asyncio.run(asyncio.wait_for(exercise_server(), timeout=30))
