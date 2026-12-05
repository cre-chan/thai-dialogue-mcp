import tomllib

import pytest

from thai_dialogue_mcp.desktop_setup import build_settings, prepare_config, save_config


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


def test_existing_config_is_backed_up_byte_for_byte(tmp_path):
    config = tmp_path / "config.toml"
    original = b'# private existing config\nmodel = "example"\n'
    config.write_bytes(original)
    settings = build_settings(tmp_path, "/usr/bin/uv", "wayu")
    updated = prepare_config(original, settings)
    backup = save_config(config, original, updated)
    assert backup is not None
    assert backup.read_bytes() == original
    assert backup.stat().st_mode & 0o777 == 0o600
    assert config.read_bytes() == updated
    assert save_config(config, updated, updated) is None
    assert len(list(tmp_path.glob("config.toml.backup-*"))) == 1


def test_rejects_invalid_or_concurrently_changed_config(tmp_path):
    settings = build_settings(tmp_path, "/usr/bin/uv", "wayu")
    with pytest.raises(tomllib.TOMLDecodeError):
        prepare_config(b"invalid = [", settings)
    config = tmp_path / "config.toml"
    config.write_bytes(b'model = "changed"')
    with pytest.raises(ValueError, match="実行中に設定ファイルが変更"):
        save_config(config, b"", prepare_config(b"", settings))
    assert config.read_bytes() == b'model = "changed"'
