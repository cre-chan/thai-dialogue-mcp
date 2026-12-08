"""Probe MCP discovery/provider metadata without loading speech models or calling Google."""

from __future__ import annotations

import argparse
import asyncio
import json
from contextlib import AsyncExitStack
from datetime import timedelta
from pathlib import Path

from safe_diagnostics import exception_details

REQUIRED_TOOLS = {"list_tts_providers", "synthesize_thai_dialogue"}


async def probe(args: argparse.Namespace, state: dict | None = None) -> dict:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    state = state if state is not None else {}
    state["stage"] = "launch"
    async with AsyncExitStack() as stack:
        project = args.project_dir.expanduser().resolve()
        read, write = await stack.enter_async_context(
            stdio_client(
                StdioServerParameters(
                    command="/bin/sh",
                    args=[
                        str(project / "scripts/start-mcp.sh"),
                        "--transport",
                        "stdio",
                        "--provider",
                        args.provider,
                    ],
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
        state["stage"] = "initialize"
        await session.initialize()
        state["stage"] = "list_tools"
        tools = {tool.name for tool in (await session.list_tools()).tools}
        if not REQUIRED_TOOLS.issubset(tools):
            raise ValueError("Required tools missing")
        state["stage"] = "list_tts_providers"
        result = await session.call_tool("list_tts_providers", {})
        if result.isError:
            raise ValueError("Provider discovery failed")
        data = json.loads(next(block.text for block in result.content if block.type == "text"))
        if data["default_provider"] != args.provider:
            raise ValueError("Unexpected default provider")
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
    parser.add_argument("--project-dir", type=Path, required=True)
    parser.add_argument("--provider", choices=["wayu", "vachana", "gemini"], default="wayu")
    parser.add_argument("--json", action="store_true", help="AI解析用の構造化出力")
    args = parser.parse_args()
    state = {"stage": "launch"}
    try:

        async def run():
            async with asyncio.timeout(40):
                return await probe(args, state)

        result = asyncio.run(run())
    except Exception as exc:  # noqa: BLE001 -- sanitize third-party connection errors
        detail = exception_details(exc, state["stage"])
        print(
            json.dumps(detail, ensure_ascii=False)
            if args.json
            else f"接続確認に失敗しました。段階: {detail['stage']}、原因: {detail['error']}"
            + (f"、HTTP: {detail['http_status']}" if "http_status" in detail else "")
        )
        raise SystemExit(1) from None
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(
            f"接続確認に成功しました。既定方式: {result['default_provider']}。音声生成は未実施です。"
        )


if __name__ == "__main__":
    main()
