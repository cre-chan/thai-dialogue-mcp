"""Install this checkout as a local MCP server for the ChatGPT desktop app."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import stat
import tempfile
import tomllib
from pathlib import Path

from .catalog import CATALOG

SERVER_NAME = "thai-dialogue"


def build_settings(project_dir: Path, uv_command: str, provider: str) -> dict:
    """Use absolute paths so GUI launches do not depend on the terminal's PATH/cwd."""
    local = CATALOG[provider]["local"]
    env = {"THAI_MCP_OUTPUT_DIR": str(project_dir / "output")}
    if local:
        # uv's network policy is independent of the server's model downloads.
        env["UV_OFFLINE"] = "1"
    return {
        "command": uv_command,
        "args": [
            "--directory",
            str(project_dir),
            "run",
            "--no-sync",
            "thai-dialogue-mcp",
            "--transport",
            "stdio",
            "--provider",
            provider,
            *(["--offline"] if local else []),
        ],
        "cwd": str(project_dir),
        "enabled": True,
        "startup_timeout_sec": 60,
        "tool_timeout_sec": 300,
        "enabled_tools": ["list_tts_providers", "synthesize_thai_dialogue"],
        # Allow forwarding an existing key; never copy its value into config.toml.
        "env_vars": [] if local else ["GEMINI_API_KEY"],
        "env": env,
    }


def settings_block(settings: dict) -> str:
    def quote(value):
        return json.dumps(value, ensure_ascii=False)

    lines = [f'[mcp_servers."{SERVER_NAME}"]']
    for key, value in settings.items():
        if isinstance(value, dict):
            literal = "{ " + ", ".join(f"{k} = {quote(v)}" for k, v in value.items()) + " }"
        else:
            literal = quote(value)
        lines.append(f"{key} = {literal}")
    return "\n".join(lines) + "\n"


def prepare_config(original: bytes, settings: dict) -> bytes:
    """Preserve existing settings byte-for-byte; refuse conflicting server registrations."""
    document = tomllib.loads(original.decode("utf-8"))
    servers = document.get("mcp_servers", {})
    if SERVER_NAME in servers:
        if servers[SERVER_NAME] == settings:
            return original
        raise ValueError(
            "thai-dialogue はすでに別の設定で登録されています。既存設定は変更していません。"
            "ChatGPTの設定 → MCP serversで登録内容を確認してください。"
        )
    combined = original + (b"\n\n" if original else b"") + settings_block(settings).encode("utf-8")
    # Also detects an existing inline mcp_servers table that cannot be extended safely.
    merged = tomllib.loads(combined.decode("utf-8"))
    if merged["mcp_servers"][SERVER_NAME] != settings:
        raise ValueError("MCP設定の検証に失敗しました。既存設定は変更していません。")
    return combined


def save_config(path: Path, original: bytes, updated: bytes) -> Path | None:
    """Atomically replace this file without leaving another copy of private settings."""
    if original == updated:
        return None
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if (path.read_bytes() if path.exists() else b"") != original:
        raise ValueError("実行中に設定ファイルが変更されました。もう一度実行してください。")
    permissions = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o600
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=".mcp-setup-", delete=False
        ) as stream:
            temporary = Path(stream.name)
            stream.write(updated)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.chmod(permissions)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return None


async def check_server(settings: dict, provider: str) -> None:
    """Check tools and provider availability in the configured process without synthesis."""
    from datetime import timedelta

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    parameters = StdioServerParameters(
        command=settings["command"],
        args=settings["args"],
        cwd=settings["cwd"],
        env={**os.environ, **settings["env"]},
    )
    async with (
        asyncio.timeout(60),
        stdio_client(parameters) as (read, write),
        ClientSession(read, write, read_timeout_seconds=timedelta(seconds=60)) as session,
    ):
        await session.initialize()
        tools = await session.list_tools()
        names = {tool.name for tool in tools.tools}
        if not set(settings["enabled_tools"]).issubset(names):
            raise ValueError("MCPの必要な2ツールを取得できませんでした。設定は保存していません。")
        result = await session.call_tool("list_tts_providers", {})

    # Tool discovery alone also works in a base-only installation.
    if result.isError:
        raise ValueError("MCPの方式一覧を取得できません。設定は保存していません。")
    data = json.loads(next(block.text for block in result.content if block.type == "text"))
    if data.get("default_provider") != provider:
        raise ValueError("MCPの既定方式を確認できません。設定は保存していません。")
    if not any(
        p.get("provider") == provider and p.get("dependency_installed") is True
        for p in data.get("providers", [])
    ):
        raise ValueError(f"{provider} の依存が未導入です。設定は保存していません。")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="ChatGPTデスクトップ用のローカルMCP設定を追加します"
    )
    parser.add_argument("--project-dir", type=Path, default=Path.cwd())
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))) / "config.toml",
    )
    parser.add_argument("--provider", choices=["wayu", "vachana", "gemini"], default="wayu")
    parser.add_argument(
        "--dry-run", action="store_true", help="追加する設定だけを表示し、保存・接続しません"
    )
    args = parser.parse_args()
    project = args.project_dir.expanduser().resolve()
    config = args.config.expanduser().resolve()
    if (
        tomllib.loads((project / "pyproject.toml").read_text())["project"]["name"]
        != "thai-dialogue-mcp"
    ):
        parser.error("thai-dialogue-mcpのリポジトリ内で実行してください。")
    uv_path = shutil.which("uv")
    if uv_path is None:
        parser.error("uvが見つかりません。uvをインストールしたターミナルで実行してください。")
    settings = build_settings(project, str(Path(uv_path).resolve()), args.provider)
    original = config.read_bytes() if config.exists() else b""
    updated = prepare_config(original, settings)
    if args.dry_run:
        print(f"保存予定: {config}\n\n{settings_block(settings)}")
        return
    print("MCPを一時起動して接続とツール一覧を確認します（音声生成は行いません）。", flush=True)
    asyncio.run(check_server(settings, args.provider))
    save_config(config, original, updated)
    print(
        f"ローカルMCP設定を保存しました: {config}"
        if original != updated
        else "同じ設定が登録済みです。"
    )
    print("ChatGPTの設定 → MCP serversでthai-dialogueをRestartし、/mcpで接続を確認してください。")
    print("dotsでMacを使う場合は、dotsプロフィールのComputersでこのMacの接続も確認してください。")


if __name__ == "__main__":
    main()
