"""Probe MCP discovery/provider metadata without loading speech models or calling Google."""

from __future__ import annotations

import argparse
import asyncio
import json
from contextlib import AsyncExitStack
from datetime import timedelta
from pathlib import Path

REQUIRED_TOOLS = {"list_tts_providers", "synthesize_thai_dialogue"}


async def probe(args: argparse.Namespace) -> dict:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.client.streamable_http import streamablehttp_client

    async with AsyncExitStack() as stack:
        if args.url:
            read, write, _ = await stack.enter_async_context(streamablehttp_client(args.url))
        else:
            project = args.project_dir.expanduser().resolve()
            read, write = await stack.enter_async_context(
                stdio_client(
                    StdioServerParameters(
                        command="/bin/sh",
                        args=[str(project / "scripts/start-mcp.sh")],
                        cwd=str(project),
                    )
                )
            )
        session = await stack.enter_async_context(
            ClientSession(
                read,
                write,
                read_timeout_seconds=timedelta(seconds=30),
            )
        )
        await session.initialize()
        tools = {tool.name for tool in (await session.list_tools()).tools}
        if not REQUIRED_TOOLS.issubset(tools):
            raise ValueError("Required tools missing")
        result = await session.call_tool("list_tts_providers", {})
        if result.isError:
            raise ValueError("Provider discovery failed")
        data = json.loads(next(block.text for block in result.content if block.type == "text"))
        # Explicit allowlist; do not dump arbitrary remote tool content.
        return {
            "connection": "ok",
            "tools": sorted(REQUIRED_TOOLS),
            "default_provider": data["default_provider"],
            "providers": [
                {
                    "provider": p["provider"],
                    "dependency_installed": p["dependency_installed"],
                    "api_key_configured": p["api_key_configured"],
                }
                for p in data["providers"]
            ],
            "audio_generation": "not_tested",
            "client_playback": "not_tested",
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="接続と方式一覧だけを検証します（音声生成なし）")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--url")
    target.add_argument("--project-dir", type=Path)
    args = parser.parse_args()
    try:

        async def run():
            async with asyncio.timeout(40):
                return await probe(args)

        result = asyncio.run(run())
    except Exception as exc:  # noqa: BLE001 -- sanitize third-party connection errors
        # SDK exception messages may include server responses or authorization details.
        parser.exit(1, f"MCP接続確認に失敗しました（{type(exc).__name__}）。\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
