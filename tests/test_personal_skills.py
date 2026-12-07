"""Protect existing personal skills and secret references in the standalone helpers."""

import argparse
import asyncio
import importlib.util
import json
import re
import shlex
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

BUNDLE = Path(__file__).resolve().parents[1] / "skills/language-drill"
sys.path.insert(0, str(BUNDLE / "scripts"))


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


def test_update_does_not_leave_saved_old_skill_copies(tmp_path):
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
    assert document.read_text() != "my local edits"
    assert len(list(destination.glob("*/SKILL.md"))) == 3
    assert list(tmp_path.iterdir()) == [destination]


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


@pytest.mark.parametrize("status", [429, 401])
def test_nested_http_diagnostics_keep_only_allowed_fields(status):
    import httpx

    diagnostics = load_script("safe_diagnostics")
    response = httpx.Response(
        status,
        headers={"Retry-After": "17", "Authorization": "sk-secret"},
        request=httpx.Request("GET", "https://private.example/?key=sk-secret"),
        text="sk-secret response body",
    )
    error = httpx.HTTPStatusError("sk-secret message", request=response.request, response=response)
    wrapped = ExceptionGroup("sk-secret wrapper", [ExceptionGroup("nested", [error])])
    detail = diagnostics.exception_details(wrapped, "initialize")
    assert detail == {
        "error": "http_error",
        "stage": "initialize",
        "http_status": status,
        "retry_after_seconds": 17,
    }
    assert "sk-secret" not in json.dumps(detail)


def test_connection_diagnostics_hide_exception_text():
    diagnostics = load_script("safe_diagnostics")
    wrapped = ExceptionGroup("private", [ConnectionError("sk-secret connection details")])
    assert diagnostics.exception_details(wrapped, "launch") == {
        "stage": "launch",
        "error": "connection_failed",
    }


@pytest.mark.parametrize("retry", ["sk-secret", "999999999", "Wed, 21 Oct 2026 07:28:00 GMT"])
def test_retry_after_output_is_numeric_and_bounded(retry):
    import httpx

    response = httpx.Response(
        429, headers={"Retry-After": retry}, request=httpx.Request("GET", "https://example.test")
    )
    error = httpx.HTTPStatusError("private", request=response.request, response=response)
    detail = load_script("safe_diagnostics").exception_details(error, "list_tools")
    assert detail["http_status"] == 429
    assert "retry_after_seconds" not in detail


def test_probe_failure_reports_stage_without_retry(monkeypatch, capsys, tmp_path):
    import httpx

    module = load_script("check_mcp")
    calls = []

    async def fail(args, state):
        calls.append(args.provider)
        state["stage"] = "list_tts_providers"
        response = httpx.Response(
            429, headers={"Retry-After": "13"}, request=httpx.Request("GET", "https://example.test")
        )
        error = httpx.HTTPStatusError("sk-secret", request=response.request, response=response)
        raise ExceptionGroup("private", [error])

    monkeypatch.setattr(module, "probe", fail)
    monkeypatch.setattr(
        sys,
        "argv",
        ["check_mcp", "--project-dir", str(tmp_path), "--provider", "vachana", "--json"],
    )
    with pytest.raises(SystemExit) as exc:
        module.main()
    assert exc.value.code == 1
    output = capsys.readouterr()
    detail = json.loads(output.out)
    assert detail["stage"] == "list_tts_providers"
    assert detail["http_status"] == 429
    assert detail["retry_after_seconds"] == 13
    assert calls == ["vachana"]
    assert "sk-secret" not in output.out + output.err


@pytest.mark.parametrize(
    ("message", "reason"),
    [
        ("unknown flag: --private sk-secret", "unsupported_option"),
        ("permission denied: sk-secret", "permission_denied"),
    ],
)
def test_init_failure_retains_exit_code_and_sanitized_reason(
    tunnel_args, monkeypatch, capsys, message, reason
):
    module = load_script("configure_tunnel")
    monkeypatch.setattr(module.shutil, "which", lambda _: "/test/tunnel-client")
    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda *a, **kw: subprocess.CompletedProcess(a[0], 64, "sk-secret output", message),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "configure_tunnel",
            "--project-dir",
            str(tunnel_args.project_dir),
            "--profile-dir",
            str(tunnel_args.profile_dir),
            "--tunnel-id",
            tunnel_args.tunnel_id,
            "--key-file",
            str(tunnel_args.key_file),
            "--apply",
            "--json",
        ],
    )
    with pytest.raises(SystemExit) as exc:
        module.main()
    assert exc.value.code == 1
    output = capsys.readouterr()
    detail = json.loads(output.out.splitlines()[-1])
    assert detail == {"stage": "tunnel_init", "exit_code": 64, "error": reason}
    assert "sk-secret" not in output.out + output.err
    assert not tunnel_args.profile_dir.exists()


def test_probe_launches_the_configured_provider_with_real_stdio(tunnel_args):
    module = load_script("check_mcp")
    repo = BUNDLE.parents[1]
    (tunnel_args.project_dir / "scripts/start-mcp.sh").write_bytes(
        (repo / "scripts/start-mcp.sh").read_bytes()
    )
    executable = tunnel_args.project_dir / ".venv/bin/thai-dialogue-mcp"
    executable.write_text(
        f"#!{sys.executable}\n"
        + """
import argparse
from mcp.server.fastmcp import FastMCP
p = argparse.ArgumentParser()
p.add_argument('--provider')
p.add_argument('--transport')
args = p.parse_args()
mcp = FastMCP('provider-check')
@mcp.tool()
def list_tts_providers() -> dict:
    return {'default_provider': args.provider, 'providers': []}
@mcp.tool()
def synthesize_thai_dialogue() -> str:
    raise RuntimeError('speech must not be called during probe')
mcp.run(transport=args.transport)
"""
    )
    executable.chmod(0o700)
    result = asyncio.run(
        module.probe(
            argparse.Namespace(project_dir=tunnel_args.project_dir, provider=tunnel_args.provider)
        )
    )
    command, _ = tunnel.profile_command(tunnel_args, "tunnel-client")
    child = shlex.split(command[command.index("--mcp-command") + 1])
    assert child[child.index("--provider") + 1] == result["default_provider"] == "vachana"
    assert result["audio_generation"] == "not_tested"


def test_skill_preview_does_not_sync_mcp_dependencies(tmp_path):
    result = subprocess.run(
        [
            sys.executable,
            str(BUNDLE / "scripts/install_skills.py"),
            "--skills-dir",
            str(tmp_path / "skills"),
            "--json",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(result.stdout)["status"] == "planned"
    assert list(tmp_path.iterdir()) == []


def test_private_key_input_is_prepared_and_checked_without_reading(tmp_path, monkeypatch):
    module = load_script("prepare_key_file")
    path = tmp_path / "secrets/runtime.key"
    assert module.prepare(path)["has_content"] is False
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700
    path.write_text("sk-secret")
    monkeypatch.setattr(Path, "read_text", lambda *a, **kw: pytest.fail("key text was read"))
    monkeypatch.setattr(Path, "read_bytes", lambda *a, **kw: pytest.fail("key bytes were read"))
    assert module.check(path)["has_content"] is True
    with pytest.raises(FileExistsError):
        module.prepare(path)
    assert len(list(path.parent.iterdir())) == 1


def test_key_check_rejects_bad_permissions_and_links(tmp_path):
    module = load_script("prepare_key_file")
    path = tmp_path / "secrets/runtime.key"
    module.prepare(path)
    path.write_text("sk-secret")
    path.chmod(0o644)
    with pytest.raises(ValueError):
        module.check(path)
    link = tmp_path / "linked-key"
    link.symlink_to(path)
    with pytest.raises(ValueError):
        module.prepare(link)


def test_distributed_zip_matches_sources_and_has_only_self_contained_skills(tmp_path):
    spec = importlib.util.spec_from_file_location(
        "build_skill_bundle", BUNDLE.parents[1] / "scripts/build_skill_bundle.py"
    )
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    first = builder.build(tmp_path / "first.zip")
    second = builder.build(tmp_path / "second.zip")
    assert first.read_bytes() == second.read_bytes() == builder.OUTPUT.read_bytes()
    with zipfile.ZipFile(first) as archive:
        assert all(
            name.startswith("language-drill-skills/") and ".." not in Path(name).parts
            for name in archive.namelist()
        )
        assert "language-drill-skills/Install.applescript" in archive.namelist()
        archive.extractall(tmp_path / "extracted")
    root = tmp_path / "extracted/language-drill-skills"
    for name in installer.RESOURCES:
        assert (root / name / "SKILL.md").is_file()
    for doc in root.rglob("*.md"):
        for link in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", doc.read_text()):
            if "://" not in link:
                assert (doc.parent / link).resolve().is_relative_to(root.resolve())
                assert (doc.parent / link).is_file()
