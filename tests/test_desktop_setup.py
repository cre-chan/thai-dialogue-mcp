import asyncio
import sys
import tomllib

import pytest

from thai_dialogue_mcp.desktop_setup import (
    build_settings,
    check_server,
    prepare_config,
    save_config,
)


@pytest.mark.parametrize("provider", ["wayu", "vachana", "gemini"])
def test_desktop_uses_prepared_environment_and_local_models_offline(tmp_path, provider):
    settings = build_settings(tmp_path, "/usr/bin/uv", provider)
    uv_args = settings["args"]
    server = uv_args.index("thai-dialogue-mcp")
    assert "--no-sync" in uv_args[:server]
    assert "--all-extras" not in uv_args
    expected = ["--transport", "stdio", "--provider", provider]
    if provider != "gemini":
        expected.append("--offline")
        assert settings["env"]["UV_OFFLINE"] == "1"
        assert "GEMINI_API_KEY" not in settings["env_vars"]
    else:
        assert "GEMINI_API_KEY" in settings["env_vars"]
    assert uv_args[server + 1 :] == expected


def test_registration_checks_the_selected_dependency_in_the_child(tmp_path):
    settings = build_settings(tmp_path, "/usr/bin/uv", "wayu")
    settings["command"] = sys.executable
    settings["args"] = [
        "-c",
        """
from mcp.server.fastmcp import FastMCP
mcp = FastMCP("base-only")
@mcp.tool()
def list_tts_providers() -> dict:
    return {"default_provider": "wayu", "providers": [
        {"provider": "vachana", "dependency_installed": True},
        {"provider": "wayu", "dependency_installed": False},
    ]}
@mcp.tool()
def synthesize_thai_dialogue() -> str:
    raise AssertionError("unexpected synthesis")
mcp.run(transport="stdio")
""",
    ]
    with pytest.raises(ValueError, match="wayu の依存が未導入"):
        asyncio.run(check_server(settings, "wayu"))


def test_adds_only_named_server_and_preserves_other_settings(tmp_path):
    original = b'# Keep comments\nmodel = "example"\n[mcp_servers.other]\ncommand = "other"\n'
    project = tmp_path / "Thai Project"
    settings = build_settings(project, "/opt/homebrew/bin/uv", "wayu")
    updated = prepare_config(original, settings)
    assert updated.startswith(original)
    parsed = tomllib.loads(updated.decode())
    assert parsed["model"] == "example"
    assert parsed["mcp_servers"]["other"]["command"] == "other"
    assert parsed["mcp_servers"]["thai-dialogue"] == settings
    assert settings["args"][1] == str(project)
    assert settings["tool_timeout_sec"] == 300
    assert settings["enabled_tools"] == ["list_tts_providers", "synthesize_thai_dialogue"]


def test_repeated_install_is_unchanged_and_conflicts_are_not_overwritten(tmp_path):
    settings = build_settings(tmp_path, "/usr/bin/uv", "wayu")
    first = prepare_config(b"", settings)
    assert prepare_config(first, settings) == first
    with pytest.raises(ValueError, match="すでに別の設定"):
        prepare_config(first, build_settings(tmp_path, "/usr/bin/uv", "vachana"))


def test_config_replacement_does_not_leave_private_old_copies(tmp_path):
    config = tmp_path / "config.toml"
    original = b'# private existing config\nmodel = "example"\n'
    config.write_bytes(original)
    settings = build_settings(tmp_path, "/usr/bin/uv", "wayu")
    updated = prepare_config(original, settings)
    assert save_config(config, original, updated) is None
    assert config.read_bytes() == updated
    assert save_config(config, updated, updated) is None
    assert list(tmp_path.iterdir()) == [config]


def test_rejects_invalid_or_concurrently_changed_config(tmp_path):
    settings = build_settings(tmp_path, "/usr/bin/uv", "wayu")
    with pytest.raises(tomllib.TOMLDecodeError):
        prepare_config(b"invalid = [", settings)
    config = tmp_path / "config.toml"
    config.write_bytes(b'model = "changed"')
    with pytest.raises(ValueError, match="実行中に設定ファイルが変更"):
        save_config(config, b"", prepare_config(b"", settings))
    assert config.read_bytes() == b'model = "changed"'
