"""Protect existing personal skills and secret references in the standalone helpers."""

import argparse
import importlib.util
import re
import shlex
import sys
from pathlib import Path

import pytest

BUNDLE = Path(__file__).resolve().parents[1] / "skills/language-drill"


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, BUNDLE / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


installer = load_script("install_skills")
tunnel = load_script("configure_tunnel")


def test_install_preview_preserves_other_skills_and_is_idempotent(tmp_path):
    destination = tmp_path / "skills"
    assert installer.install(destination, BUNDLE)["status"] == "planned"
    assert not destination.exists()
    other = destination / "another-skill/SKILL.md"
    other.parent.mkdir(parents=True)
    other.write_text("keep this skill")
    result = installer.install(destination, BUNDLE, apply=True)
    assert result["status"] == "installed"
    assert len(result["changed"]) == 3
    assert other.read_text() == "keep this skill"
    assert installer.install(destination, BUNDLE, apply=True)["status"] == "unchanged"
    assert not (tmp_path / "skill-backups").exists()


def test_update_backs_up_edits_outside_skill_discovery(tmp_path):
    destination = tmp_path / "skills"
    installer.install(destination, BUNDLE, apply=True)
    name = "language-drill-practice"
    document = destination / name / "SKILL.md"
    document.write_text("my local edits")
    with pytest.raises(ValueError, match="--update"):
        installer.install(destination, BUNDLE, apply=True)
    assert document.read_text() == "my local edits"
    result = installer.install(destination, BUNDLE, apply=True, update=True)
    assert result["changed"] == [name]
    backup = Path(result["backups"][0])
    assert backup.parent == tmp_path / "skill-backups"
    assert (backup / "SKILL.md").read_text() == "my local edits"
    assert document.read_text() != "my local edits"
    assert len(list(destination.glob("*/SKILL.md"))) == 3


def test_installed_skills_have_self_contained_references_and_scripts(tmp_path):
    installer.install(tmp_path, BUNDLE, apply=True)
    for name in installer.RESOURCES:
        skill = tmp_path / name
        text = (skill / "SKILL.md").read_text()
        assert f"name: {name}\n" in text
        for doc in skill.rglob("*.md"):
            for link in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", doc.read_text()):
                if "://" not in link:
                    target = (doc.parent / link).resolve()
                    assert target.is_relative_to(skill.resolve())
                    assert target.is_file()
        if name != "language-drill-practice":
            assert (skill / "scripts/check_mcp.py").is_file()
            assert (skill / "scripts/configure_tunnel.py").is_file()


def test_existing_symlink_skill_is_not_overwritten(tmp_path):
    destination = tmp_path / "skills"
    destination.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (destination / "language-drill-setup").symlink_to(elsewhere, target_is_directory=True)
    with pytest.raises(ValueError, match="シンボリックリンク"):
        installer.install(destination, BUNDLE, apply=True, update=True)
    assert list(elsewhere.iterdir()) == []
    assert not (destination / "language-drill-practice").exists()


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
        project_dir=project,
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
        "--transport",
        "stdio",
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


def test_tunnel_requires_prepared_project(tunnel_args):
    (tunnel_args.project_dir / ".venv/bin/thai-dialogue-mcp").unlink()
    with pytest.raises(ValueError, match="ランチャーと仮想環境"):
        tunnel.profile_command(tunnel_args, "tunnel-client")


@pytest.mark.parametrize(
    ("script", "option"),
    [("configure_tunnel", "--url"), ("configure_tunnel", "--transport"), ("check_mcp", "--url")],
)
def test_helpers_reject_network_target_options(tunnel_args, monkeypatch, capsys, script, option):
    module = load_script(script)
    argv = [script, "--project-dir", str(tunnel_args.project_dir)]
    if script == "configure_tunnel":
        argv.extend(["--tunnel-id", tunnel_args.tunnel_id, "--key-file", str(tunnel_args.key_file)])
    argv.extend([option, "unused"])
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit) as exc:
        module.main()
    assert exc.value.code == 2
    assert "unrecognized arguments" in capsys.readouterr().err
