"""Exercise a real stdio MCP client/server, including local MMS inference."""

import asyncio
import json
import os
import sys
from datetime import timedelta
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    root = Path(__file__).resolve().parents[1]
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "thai_dialogue_mcp.server"],
        env={**os.environ, "THAI_MCP_OUTPUT_DIR": str(root / "output")},
    )
    request = json.loads((root / "examples/cafe.json").read_text(encoding="utf-8"))
    async with (
        stdio_client(parameters) as (read, write),
        ClientSession(read, write, read_timeout_seconds=timedelta(minutes=5)) as client,
    ):
        await client.initialize()
        response = await client.call_tool("synthesize_thai_dialogue", request)
        print(response.content[0].text)
        if response.isError:
            raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
