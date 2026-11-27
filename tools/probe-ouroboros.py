"""MCP initialize/list-tools only. Does not ask any model to execute a task."""
import asyncio
import json
import os
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


async def probe():
    params = StdioServerParameters(
        command=str(ROOT / ".tools/ouroboros-env/Scripts/ooo.exe"),
        args=["mcp", "serve", "--runtime", "codex", "--llm-backend", "codex"],
        env=dict(os.environ, OUROBOROS_TELEMETRY="0"))
    output = ROOT / ".vanguard/verification"
    output.mkdir(parents=True, exist_ok=True)
    with (output / "ouroboros.stderr.log").open("w", encoding="utf-8") as errors:
        async with stdio_client(params, errlog=errors) as (read, write):
            async with ClientSession(read, write) as session:
                result = await session.initialize()
                listing = await session.list_tools()
                data = {"initialized": True, "server": result.server_info.name,
                        "tools": [t.name for t in listing.tools], "model_invoked": False}
                (output / "ouroboros-mcp.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
                print(json.dumps({"initialized": True, "server": data["server"],
                                  "tool_count": len(listing.tools), "model_invoked": False}, indent=2))


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(probe(), timeout=30))
