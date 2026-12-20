"""Run the update tools on a disposable checkout; no live network, keys or models."""

import asyncio
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from thai_dialogue_mcp import installation_lock, server
from thai_dialogue_mcp import updater as u

OLD, NEW = "v0.9.0", "v0.10.0"


@pytest.fixture
def site(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    package = root / u.PACKAGE
    source = Path(__file__).resolve().parents[1]
    shutil.copytree(source / u.PACKAGE, package, ignore=shutil.ignore_patterns("__pycache__"))
    (root / ".gitignore").write_text("__pycache__/\n")
    (root / "uv.lock").write_text("same")
    readme = root / "README.md"
    readme.write_text("original")
    card = package / "player.html"

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

    git("init", "-q")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.invalid")
    git("config", "commit.gpgsign", "false")
    git("remote", "add", "origin", u.ORIGIN)
    tags = {}

    def commit(tag):
        git("add", ".")
        git("commit", "-qm", tag)
        git("tag", tag)
        tags[tag] = git("rev-parse", "HEAD")
        return tags[tag]

    old = commit(OLD)
    card.write_text("updated")
    with (package / "server.py").open("a") as code:
        code.write("\n# next release\n")
    readme.write_text("not installed")
    new = commit(NEW)
    git("checkout", "--detach", "-q", old)
    matrix = {OLD: {"compatible": [OLD, NEW], "incompatible": []}}
    release = {"tag_name": NEW, "prerelease": False, "draft": False}
    calls = []
    real_git = u.git

    def offline_git(cwd, *args, **kwargs):
        if args[0] == "fetch":
            calls.append(args)
            assert args[-2:] == (u.ORIGIN, f"refs/tags/{NEW}:refs/tags/{NEW}")
            return b""  # The exact tags and blobs already exist in this fixture.
        assert args[0] != "ls-remote" or args[1] == "--get-url"
        return real_git(cwd, *args, **kwargs)

    monkeypatch.setattr(u, "git", offline_git)
    monkeypatch.setattr(u, "read_json", {u.LATEST: release, u.MATRIX: matrix}.__getitem__)
    monkeypatch.setattr(u, "official_tags", lambda: tags)
    monkeypatch.setattr(server, "ROOT", root)
    monkeypatch.setattr(server, "STARTED", None)
    return SimpleNamespace(
        root=root,
        git=git,
        tags=tags,
        matrix=matrix,
        release=release,
        old=old,
        new=new,
        card=card,
        calls=calls,
        update=u.Updater(root, "wayu"),
    )


def test_stdio_tool_contract_and_real_diagnostic(site):
    async def run():
        mcp = server.create_server(enable_updates=True)
        async with create_connected_server_and_client_session(mcp) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert tools["check_for_updates"].annotations.readOnlyHint
            update = tools["update_mcp"]
            assert update.annotations.destructiveHint
            assert set(update.inputSchema["properties"]) == {
                "confirmed",
                "approved_version",
                "approved_commit",
                "prepared_skill_revision",
            }

            async def call(name, **args):
                result = await client.call_tool(name, args)
                assert not result.isError
                return json.loads(result.content[0].text)

            for field in ("url", "command", "path"):
                refused = await client.call_tool(
                    "update_mcp",
                    {
                        "approved_version": NEW,
                        "approved_commit": site.new,
                        "confirmed": True,
                        field: "not-for-output",
                    },
                )
                assert refused.isError and "not-for-output" not in refused.content[0].text
            offer = await call("check_for_updates", skill_revision=site.old)
            assert offer["status"] == "available" and not offer["requires_skill_update"]
            assert offer["latest_version"] == NEW and offer["latest_commit"] == site.new
            assert site.calls == [] and not site.update.state.exists()
            done = await call(
                "update_mcp", approved_version=NEW, approved_commit=site.new, confirmed=True
            )
            assert done["status"] == "restart_pending"
            again = await call("check_for_updates", skill_revision=site.old)
            assert again["installed_version"] == NEW and again["running_version"] == OLD
            assert again["status"] == "restart_pending"

    asyncio.run(run())
    assert site.card.read_text() == "updated"
    assert (site.root / "README.md").read_text() == "original"
    assert site.git("rev-parse", "HEAD") == site.old
    assert not site.update.pending.exists()
    restarted = u.Updater(site.root, "wayu")
    assert restarted.check(site.old)["status"] == "current"


@pytest.mark.parametrize(
    "case",
    [
        "decline",
        "no_check",
        "stale",
        "expired",
        "moved",
        "pinned",
        "branch",
        "offline",
        "unknown",
        "conflict",
        "invalid",
        "prerelease",
    ],
)
def test_no_fetch_when_approval_or_compatibility_is_missing(site, case, monkeypatch):
    updater = site.update
    if case == "offline":

        def fail(url):
            raise OSError("private data")

        monkeypatch.setattr(u, "read_json", fail)
    if case == "pinned":
        (site.root / ".git/thai-dialogue-pinned").touch()
    if case == "branch":
        site.git("switch", "-q", "-c", "work")
    if case == "unknown":
        site.matrix[OLD]["compatible"].remove(NEW)
    if case == "conflict":
        site.matrix[OLD]["incompatible"].append(NEW)
    if case == "invalid":
        site.release["tag_name"] = "../bad"
    if case == "prerelease":
        site.release["prerelease"] = True
    if case != "no_check":
        report = u.safe_call(updater.check, site.old)
        assert "private data" not in str(report)
    if case == "moved":
        site.tags[NEW] = "1" * 40
    if case == "expired":
        monkeypatch.setattr(u.time, "monotonic", lambda: 10**12)
    result = u.safe_call(
        updater.apply, NEW, site.old if case == "stale" else site.new, case != "decline", None
    )
    assert result["status"] == "held"
    assert not site.calls and site.card.read_text() != "updated"
    assert not updater.state.exists()


def test_joint_update_requires_verified_skill_revision(site):
    site.matrix[OLD] = {"compatible": [OLD], "incompatible": [NEW]}
    site.matrix[NEW] = {"compatible": [NEW], "incompatible": []}
    for prepared in (None, site.old, site.new):
        assert site.update.check(site.old)["requires_skill_update"]
        result = u.safe_call(site.update.apply, NEW, site.new, True, prepared)
        assert result["status"] == ("restart_pending" if prepared == site.new else "held")
    assert len(site.calls) == 1


@pytest.mark.parametrize("case", ["edited", "staged", "extra", "dependency", "diagnostic", "busy"])
def test_protect_existing_files_and_rollback(site, case, monkeypatch):
    if case == "edited":
        site.card.write_text("my edit")
    if case == "staged":
        site.card.write_text("staged")
        site.git("add", ".")
    if case == "extra":
        (site.card.parent / "extra.py").touch()
    if case == "dependency":
        site.git("checkout", "--detach", "-q", site.new)
        (site.root / "uv.lock").write_text("changed")
        site.git("commit", "-qam", "dependency")
        site.new = site.tags[NEW] = site.git("rev-parse", "HEAD")
        site.git("tag", "-f", NEW)
        site.git("checkout", "--detach", "-q", site.old)
    if case == "diagnostic":

        def fail(root, provider):
            assert site.card.read_text() == "updated"
            raise u.Hold("diagnostic_failed")

        monkeypatch.setattr(u, "probe", fail)

    original = site.card.read_bytes()
    site.update.check(site.old)

    def apply():
        return u.safe_call(site.update.apply, NEW, site.new, True, None)

    if case == "busy":
        with installation_lock(site.root, exclusive=False):
            assert apply()["reason"] == "busy"
    else:
        result = apply()
        assert result["reason"] == {
            "dependency": "setup_change_required",
            "diagnostic": "diagnostic_failed",
        }.get(case, "local_edits")
    assert site.card.read_bytes() == original
    assert not site.update.pending.exists() and not site.update.state.exists()


def test_recover_interrupted_installation(site):
    original = site.card.read_bytes()
    site.update.pending.write_text(f"{site.old} {site.new}\n")
    site.card.write_text("updated")
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-c",
            "import sys; sys.path.insert(0, 'src'); import thai_dialogue_mcp.server",
        ],
        cwd=site.root,
        check=True,
    )
    assert site.card.read_bytes() == original
    assert not site.update.pending.exists()


def test_restart_after_joint_update_detects_unfinished_skills(site):
    site.matrix[OLD] = {"compatible": [OLD], "incompatible": [NEW]}
    site.matrix[NEW] = {"compatible": [NEW], "incompatible": []}
    site.git("checkout", "--detach", "-q", site.new)
    restarted = u.Updater(site.root, "wayu")
    assert restarted.check(site.old)["status"] == "skill_update_required"
    assert restarted.check(site.new)["status"] == "current"
    assert restarted.offer is None


def test_tag_resolution_and_duplicate_metadata(monkeypatch):
    tag, commit = "a" * 40, "b" * 40
    refs = f"{tag}\trefs/tags/{NEW}\n{commit}\trefs/tags/{NEW}^{{}}\n"
    monkeypatch.setattr(u, "git", lambda *args: refs.encode())
    assert u.official_tags() == {NEW: commit}
    with pytest.raises(u.Hold, match="invalid_metadata"):
        json.loads('{"x": 1, "x": 2}', object_pairs_hook=u.unique)


def test_two_processes_cannot_apply_the_same_decision(site):
    second = u.Updater(site.root, "wayu")
    for app in (site.update, second):
        assert app.check(site.old)["status"] == "available"
    assert site.update.apply(NEW, site.new, True, None)["status"] == "restart_pending"
    assert u.safe_call(second.apply, NEW, site.new, True, None)["reason"] == "recheck"
    assert len(site.calls) == 1


def test_protect_local_edits_during_crash_recovery(site):
    site.update.pending.write_text(f"{site.old} {site.new}\n")
    site.card.write_text("user edit")
    with pytest.raises(u.Hold, match="recovery_required"):
        site.update.recover()
    assert site.card.read_text() == "user edit"


def test_unsupported_origin_does_not_receive_any_network_request(site, monkeypatch):
    site.git("remote", "set-url", "origin", "https://example.invalid/test.git")
    monkeypatch.setattr(u, "read_json", lambda _: pytest.fail("unexpected request"))
    assert u.safe_call(site.update.check, site.old)["reason"] == "unsupported_origin"


def test_consecutive_upgrades_use_installed_record_instead_of_head(site, monkeypatch):
    tag = "v0.11.0"
    site.git("checkout", "--detach", "-q", NEW)
    site.card.write_text("third")
    site.git("commit", "-qam", "third")
    candidate = site.tags[tag] = site.git("rev-parse", "HEAD")
    site.git("checkout", "--detach", "-q", site.old)
    site.update.check(site.old)
    site.update.apply(NEW, site.new, True, None)
    site.matrix[OLD]["compatible"].append(tag)
    site.release["tag_name"] = tag
    restarted = u.Updater(site.root, "wayu")
    monkeypatch.setattr(restarted, "fetch", lambda offer: None)
    assert restarted.check(site.old)["installed_version"] == NEW
    assert restarted.apply(tag, candidate, True, None)["status"] == "restart_pending"
    assert site.card.read_text() == "third"
    assert site.git("rev-parse", "HEAD") == site.old
