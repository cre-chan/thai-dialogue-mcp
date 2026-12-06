"""Protect personal config and secret references when using the standalone helpers."""

import argparse
import importlib.util
import json
import shlex
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parents[1] / "plugins/language-drill"


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, PLUGIN / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


installer = load_script("install_personal")
tunnel = load_script("configure_tunnel")


def test_personal_install_preserves_catalog_and_is_idempotent(tmp_path):
    catalog = tmp_path / ".agents/plugins/marketplace.json"
    catalog.parent.mkdir(parents=True)
    other = {"name": "existing", "source": {"source": "local", "path": "./other"}}
    original = (
        b'{"name":"my-marketplace","private_option":true,"plugins":['
        + (json.dumps(other).encode())
        + b"]}"
    )
    catalog.write_bytes(original)
    preview = installer.install(tmp_path, PLUGIN, None)
    assert preview["status"] == "planned"
    assert catalog.read_bytes() == original
    assert not (tmp_path / ".codex").exists()
    installed = installer.install(tmp_path, PLUGIN, None, apply=True)
    parsed = json.loads(catalog.read_bytes())
    assert parsed["name"] == "my-marketplace"
    assert parsed["private_option"] is True
    assert parsed["plugins"][0] == other
    assert Path(installed["backups"][0]).read_bytes() == original
    assert Path(installed["backups"][0]).stat().st_mode & 0o777 == 0o600
    before = catalog.read_bytes()
    assert installer.install(tmp_path, PLUGIN, None, apply=True)["status"] == "unchanged"
    assert catalog.read_bytes() == before
    assert len(list(catalog.parent.glob("*.backup-*"))) == 1


def test_personal_association_is_private_and_survives_an_update(tmp_path):
    app_id = installer.normalize_app_id("plugin_asdk_app_test0123456789")
    source_apps = (PLUGIN / ".app.json").read_bytes()
    installed = installer.install(tmp_path, PLUGIN, app_id, apply=True)
    destination = Path(installed["plugin_path"])
    apps = destination / ".app.json"
    assert json.loads(apps.read_bytes())["apps"]["thai-dialogue"]["id"] == app_id
    assert (PLUGIN / ".app.json").read_bytes() == source_apps
    (destination / "references/drill.md").write_text("my local changes")
    with pytest.raises(ValueError, match="--update"):
        installer.install(tmp_path, PLUGIN, None, apply=True)
    updated = installer.install(tmp_path, PLUGIN, None, apply=True, update=True)
    assert json.loads(apps.read_bytes())["apps"]["thai-dialogue"]["id"] == app_id
    assert (Path(updated["backups"][0]) / "references/drill.md").read_text() == "my local changes"
    assert (destination / ".codex-plugin/plugin.json").is_file()


def test_invalid_or_conflicting_marketplace_is_not_changed(tmp_path):
    catalog = tmp_path / ".agents/plugins/marketplace.json"
    catalog.parent.mkdir(parents=True)
    for original in (
        b"invalid JSON",
        b"[]",
        b'{"name":"mine","plugins":["invalid-entry"]}',
        (
            b'{"name":"mine","plugins":[{"name":"language-drill",'
            b'"source":{"source":"local","path":"./somewhere-else"}}]}'
        ),
    ):
        catalog.write_bytes(original)
        with pytest.raises((ValueError, TypeError)):
            installer.install(tmp_path, PLUGIN, None, apply=True, update=True)
        assert catalog.read_bytes() == original
        assert not (tmp_path / ".codex").exists()


def test_installer_refuses_symlink_destinations(tmp_path):
    user = tmp_path / "user"
    other = tmp_path / "other"
    user.mkdir()
    other.mkdir()
    (user / ".codex").symlink_to(other, target_is_directory=True)
    with pytest.raises(ValueError, match="通常のパス"):
        installer.install(user, PLUGIN, None, apply=True)
    assert list(other.iterdir()) == []


@pytest.fixture
def tunnel_args(tmp_path):
    project = tmp_path / "Thai Project's checkout"
    (project / "scripts").mkdir(parents=True)
    (project / "scripts/start-mcp.sh").write_text("#!/bin/sh\n")
    (project / ".venv/bin").mkdir(parents=True)
    (project / ".venv/bin/thai-dialogue-mcp").touch()
    key = tmp_path / "private key"
    key.write_text("a-test-secret-that-must-not-appear-in-argv")
    key.chmod(0o600)
    return argparse.Namespace(
        name="thai-test",
        profile_dir=tmp_path / "profiles",
        tunnel_id="tunnel_test0123456789",
        key_file=key,
        transport="stdio",
        project_dir=project,
        url=None,
        provider="vachana",
    )


def test_tunnel_uses_key_reference_and_quotes_stdio_paths(tunnel_args):
    command, profile = tunnel.profile_command(tunnel_args, "/usr/local/bin/tunnel-client")
    assert not profile.exists()
    assert not profile.parent.exists()
    assert tunnel_args.key_file.read_text() not in " ".join(command)
    assert (
        command[command.index("--control-plane-api-key-ref") + 1] == f"file:{tunnel_args.key_file}"
    )
    child = shlex.split(command[command.index("--mcp-command") + 1])
    assert child == [
        "/bin/sh",
        str(tunnel_args.project_dir / "scripts/start-mcp.sh"),
        "--provider",
        "vachana",
    ]
    assert "--mcp-server-url" not in command


def test_tunnel_rejects_profile_collision_and_world_readable_keys(tunnel_args):
    tunnel_args.key_file.chmod(0o644)
    with pytest.raises(ValueError, match="chmod 600"):
        tunnel.profile_command(tunnel_args, "tunnel-client")
    tunnel_args.key_file.chmod(0o600)
    profile = tunnel_args.profile_dir / "thai-test.yaml"
    profile.parent.mkdir()
    profile.write_text("existing configuration")
    with pytest.raises(ValueError, match="同名プロファイル"):
        tunnel.profile_command(tunnel_args, "tunnel-client")
    assert profile.read_text() == "existing configuration"


def test_tunnel_http_target_and_credentials_validation(tunnel_args):
    tunnel_args.transport = "http"
    tunnel_args.project_dir = None
    with pytest.raises(ValueError, match="MCPの起動側"):
        tunnel_args.url = "http://127.0.0.1:3000/mcp"
        tunnel.profile_command(tunnel_args, "tunnel-client")
    tunnel_args.provider = None
    tunnel_args.url = "http://127.0.0.1:3000/mcp"
    command, _ = tunnel.profile_command(tunnel_args, "tunnel-client")
    assert command[command.index("--mcp-server-url") + 1] == tunnel_args.url
    assert "--mcp-command" not in command
    for invalid in (
        "http://example.com/mcp",
        "https://user:secret@example.com/mcp",
        "https://example.com/mcp?key=secret",
        "ftp://127.0.0.1/mcp",
    ):
        tunnel_args.url = invalid
        with pytest.raises(ValueError):
            tunnel.profile_command(tunnel_args, "tunnel-client")
