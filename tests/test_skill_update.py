"""Exercise the approved overwrite example on an isolated installation."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

OPS = Path(__file__).resolve().parents[1] / "skills/language-drill/references/operations.md"
EXAMPLE = (
    OPS.read_text().split("### 承認した版だけ", 1)[1].split("```sh\n", 1)[1].split("```", 1)[0]
)


@pytest.fixture
def installation(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path, text=True).strip()

    git("init", "--quiet")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.invalid")
    git("config", "commit.gpgsign", "false")
    src = tmp_path / "src/thai_dialogue_mcp"
    src.mkdir(parents=True)
    for name in ("__init__", "audio", "catalog", "providers", "desktop_setup"):
        (src / f"{name}.py").touch()
    (tmp_path / "uv.lock").touch()
    (tmp_path / "README.md").write_text("original")
    revisions = []
    for version in ("one", "two", "three", "dependency"):
        (src / "server.py").write_text(version)
        (src / "player.html").write_text(version)
        (tmp_path / "README.md").write_text(version)
        if version == "dependency":
            (tmp_path / "uv.lock").write_text("new dependency")
        git("add", ".")
        git("commit", "-qm", version)
        git("tag", f"v0.0.{len(revisions)}")
        revisions.append(git("rev-parse", "HEAD"))
    git("checkout", "--detach", "-q", revisions[0])
    python = tmp_path / ".venv/bin/python"
    python.parent.mkdir(parents=True)
    python.symlink_to(sys.executable)
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/check_mcp.py").write_text(
        "import sys\nfrom pathlib import Path\n"
        "assert sys.argv[1:] == ['--project-dir', '../..', '--provider', 'wayu']\n"
        "assert Path('server.py').read_text() == Path('player.html').read_text()\n"
        "sys.exit(Path('../../fail').exists())\n"
    )

    def apply(start, end):
        env = dict(
            os.environ,
            THAI_DRILL_SKILL=str(tmp_path),
            THAI_PROVIDER="wayu",
            old=revisions[start],
            new=revisions[end],
            tag=f"v0.0.{end}",
        )
        return subprocess.run(["sh", "-c", EXAMPLE], check=False, cwd=tmp_path, env=env).returncode

    return src, revisions, apply


def test_consecutive_updates_and_failed_probe(tmp_path, installation):
    src, revisions, apply = installation
    record = tmp_path / ".git/thai-dialogue-installed"
    assert apply(0, 1) == 0
    assert record.read_text().split() == ["v0.0.1", revisions[1]]
    (tmp_path / "fail").touch()
    assert apply(1, 2) != 0
    assert (src / "server.py").read_text() == (src / "player.html").read_text() == "two"
    assert record.read_text().split() == ["v0.0.1", revisions[1]]
    (tmp_path / "fail").unlink()
    assert apply(1, 2) == 0
    assert (src / "server.py").read_text() == (src / "player.html").read_text() == "three"
    assert (tmp_path / "README.md").read_text() == "one"
    assert (tmp_path / ".git/HEAD").read_text().strip() == revisions[0]
    assert not record.with_suffix(".lock").exists()


@pytest.mark.parametrize(
    "reason", ["edited", "pinned", "busy", "dependency", "stale", "tag_changed"]
)
def test_hold_preserves_existing_installation(tmp_path, installation, reason):
    src, _, apply = installation
    record = tmp_path / ".git/thai-dialogue-installed"
    if reason == "tag_changed":
        subprocess.check_call(["git", "tag", "-f", "v0.0.1", "HEAD"], cwd=tmp_path)
    if reason == "edited":
        (src / "server.py").write_text("local edits")
    if reason == "pinned":
        (tmp_path / ".git/thai-dialogue-pinned").touch()
    if reason == "busy":
        record.with_suffix(".lock").mkdir()
    assert apply(1 if reason == "stale" else 0, 3 if reason == "dependency" else 1) != 0
    assert (src / "server.py").read_text() == ("local edits" if reason == "edited" else "one")
    assert (src / "player.html").read_text() == "one"
    assert not record.exists()
    assert record.with_suffix(".lock").exists() == (reason == "busy")
