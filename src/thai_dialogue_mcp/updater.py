"""Explicit, in-place updates for the personal stdio server's dedicated Git checkout."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import fcntl, installation_lock

REPO = "cre-chan/thai-dialogue-mcp"
ORIGIN = f"https://github.com/{REPO}.git"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
MATRIX = f"https://raw.githubusercontent.com/{REPO}/main/compatibility.json"
PACKAGE = Path("src/thai_dialogue_mcp")
FILES = ("audio.py", "catalog.py", "providers.py", "server.py", "updater.py", "player.html")
TAG = re.compile(r"v(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")
SHA = re.compile("[a-f0-9]{40}")


class Hold(Exception):
    """Only fixed reason codes may cross the MCP boundary."""


def require(condition, reason):
    if not condition:
        raise Hold(reason)


def version(tag):
    require(isinstance(tag, str) and TAG.fullmatch(tag), "invalid_release")
    return tuple(map(int, tag[1:].split(".")))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise Hold("redirect")


def unique(items):
    require(len(dict(items)) == len(items), "invalid_metadata")
    return dict(items)


def read_json(url):
    with urllib.request.build_opener(NoRedirect).open(url, timeout=4) as response:
        raw = response.read(1_000_001)
    require(len(raw) <= 1_000_000, "invalid_metadata")
    return json.loads(raw, object_pairs_hook=unique)


def git(root, *args, timeout=5):
    # Keep Git non-interactive. Never forward keys, askpass or Git overrides.
    env = {k: os.environ[k] for k in ("PATH", "TMPDIR") if k in os.environ}
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TERMINAL_PROMPT="0",
        GIT_OPTIONAL_LOCKS="0",
        GIT_NO_REPLACE_OBJECTS="1",
    )
    return subprocess.run(
        [
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "http.followRedirects=false",
            "-c",
            "credential.helper=",
            "-c",
            "protocol.allow=never",
            "-c",
            "protocol.https.allow=always",
            *args,
        ],
        cwd=root,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=timeout,
    ).stdout


def official_tags():
    refs = {}
    for line in git("/", "ls-remote", "--tags", ORIGIN).decode().splitlines():
        sha, ref = line.split()
        tag = ref.removeprefix("refs/tags/")
        if TAG.fullmatch(tag.removesuffix("^{}")) and SHA.fullmatch(sha):
            refs[tag] = sha
    return {t: refs.get(t + "^{}", sha) for t, sha in refs.items() if TAG.fullmatch(t)}


def identify(tags, sha):
    matches = [tag for tag, commit in tags.items() if commit == sha]
    require(len(matches) == 1, "unknown_version")
    return matches[0]


def compatible(matrix, skill, target):
    row = matrix.get(skill)
    require(
        isinstance(row, dict) and set(row) == {"compatible", "incompatible"},
        "unknown_compatibility",
    )
    seen = set()
    for group in row.values():
        require(isinstance(group, list), "invalid_metadata")
        for tag in group:
            version(tag)
            require(tag not in seen, "invalid_metadata")
            seen.add(tag)
    require(target in seen, "unknown_compatibility")
    return target in row["compatible"]


@dataclass(frozen=True)
class Offer:
    installed: str
    skill: str
    tag: str
    commit: str
    needs_skills: bool


def replace(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(data)
            tmp.close()
            if path.is_file():
                os.chmod(tmp.name, path.stat().st_mode & 0o777)
                # Invalidate timestamp-based bytecode even for a same-size edit.
                if int(path.stat().st_mtime) == int(os.stat(tmp.name).st_mtime):
                    os.utime(tmp.name, (time.time(), path.stat().st_mtime + 1))
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def probe(root, provider):
    # Start a fresh interpreter against the replaced source, without model/API calls.
    code = """
import asyncio, json, sys
sys.path.insert(0, 'src')
from thai_dialogue_mcp.server import create_server
from mcp.shared.memory import create_connected_server_and_client_session
async def check():
    server = create_server(default_provider=sys.argv[1], enable_updates=True)
    async with create_connected_server_and_client_session(server) as client:
        tools = {t.name for t in (await client.list_tools()).tools}
        if not {'check_for_updates','update_mcp','list_tts_providers','synthesize_thai_dialogue'} <= tools:
            raise RuntimeError()
        result = await client.call_tool('list_tts_providers', {})
        if result.isError or json.loads(result.content[0].text)['default_provider'] != sys.argv[1]:
            raise RuntimeError()
asyncio.run(check())
"""
    try:
        subprocess.run(
            [sys.executable, "-I", "-B", "-c", code, provider],
            cwd=root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=20,
            env={"PATH": os.defpath, "THAI_MCP_PROBE": "1"},
        )
    except (OSError, subprocess.SubprocessError):
        raise Hold("diagnostic_failed") from None


class Updater:
    def __init__(self, root, provider):
        self.root = root
        self.provider = provider
        self.state = root / ".git/thai-dialogue-installed"
        self.pending = root / ".git/thai-dialogue-pending"
        self.mutex = threading.Lock()
        self.offer = None
        try:
            self.running = self.installed() if (root / ".git").is_dir() else ""
        except (OSError, ValueError):
            self.running = ""

    def installed(self):
        if self.state.is_file():
            return (self.state.read_text().strip().split() or [""])[-1]
        return (self.root / ".git/HEAD").read_text().strip()

    def local(self):
        require(
            fcntl
            and (self.root / ".git").is_dir()
            and (self.root / ".git").resolve() == self.root / ".git",
            "unsupported_installation",
        )
        require(not self.pending.exists(), "recovery_required")
        require(not (self.root / ".git/thai-dialogue-pinned").exists(), "pinned")
        require(SHA.fullmatch((self.root / ".git/HEAD").read_text().strip()), "development")
        require(
            git(self.root, "remote", "get-url", "origin").decode().strip() == ORIGIN
            and git(self.root, "ls-remote", "--get-url", ORIGIN).decode().strip() == ORIGIN,
            "unsupported_origin",
        )
        current = self.installed()
        require(SHA.fullmatch(current), "invalid_record")
        return current

    def inspect(self, skill_revision):
        current = self.local()
        release = read_json(LATEST)
        require(release["draft"] is False and release["prerelease"] is False, "invalid_release")
        tag = release["tag_name"]
        version(tag)
        tags = official_tags()
        installed = identify(tags, current)
        skill = identify(tags, skill_revision)
        require(tag in tags, "invalid_release")
        info = {
            "installed_version": installed,
            "running_version": identify(tags, self.running),
            "skill_version": skill,
            "latest_version": tag,
            "latest_commit": tags[tag],
        }
        if current != self.running:
            return dict(info, status="restart_pending"), None
        if version(installed) > version(tag):
            return dict(info, status="current"), None
        matrix = read_json(MATRIX)
        require(isinstance(matrix, dict), "invalid_metadata")
        needs_skills = not compatible(matrix, skill, tag)
        if installed == tag and not needs_skills:
            return dict(info, status="current"), None
        if needs_skills:
            require(
                compatible(matrix, tag, tag) and version(tag) > version(skill),
                "unknown_compatibility",
            )
        if installed == tag:
            return dict(info, status="skill_update_required", requires_skill_update=True), None
        offer = Offer(current, skill_revision, tag, tags[tag], needs_skills)
        return dict(info, status="available", requires_skill_update=needs_skills), offer

    def check(self, skill_revision):
        with self.mutex:
            self.offer = None
            info, offer = self.inspect(skill_revision)
            if offer:
                self.offer = (offer, time.monotonic())
            return info

    def apply(self, approved_version, approved_commit, confirmed, prepared_skill_revision):
        with self.mutex:
            pending, self.offer = self.offer, None
            require(confirmed is True and pending, "confirmation_required")
            offer, start = pending
            require(
                time.monotonic() - start < 600
                and (approved_version, approved_commit) == (offer.tag, offer.commit),
                "recheck",
            )
            require(
                prepared_skill_revision == (offer.commit if offer.needs_skills else None),
                "skill_preparation",
            )
            _, fresh = self.inspect(offer.skill)
            require(offer == fresh, "recheck")
            require(
                os.access(self.root / PACKAGE, os.W_OK) and os.access(self.state.parent, os.W_OK),
                "not_writable",
            )
            self.fetch(offer)
            with installation_lock(self.root, exclusive=True):
                require(self.local() == offer.installed, "recheck")
                self.install(offer)
            return {
                "status": "restart_pending",
                "installed_version": offer.tag,
                "requires_skill_update": offer.needs_skills,
            }

    def fetch(self, offer):
        ref = "refs/tags/" + offer.tag
        git(
            self.root,
            "fetch",
            "--no-tags",
            "--no-write-fetch-head",
            "--no-recurse-submodules",
            ORIGIN,
            f"{ref}:{ref}",
            timeout=30,
        )
        require(
            git(self.root, "rev-parse", ref + "^{commit}").decode().strip() == offer.commit,
            "tag_changed",
        )
        git(self.root, "merge-base", "--is-ancestor", offer.installed, offer.commit)

    def snapshot(self, sha):
        tree = git(self.root, "ls-tree", "-r", sha, "--", str(PACKAGE)).decode().splitlines()
        entries = {line.split("\t")[1]: line.split()[0] for line in tree}
        require(
            set(entries) == {str(PACKAGE / n) for n in (*FILES, "__init__.py", "desktop_setup.py")}
            and all(mode == "100644" for mode in entries.values()),
            "layout_changed",
        )
        return {
            self.root / PACKAGE / n: git(self.root, "show", f"{sha}:{PACKAGE}/{n}") for n in FILES
        }

    def install(self, offer):
        old, new = offer.installed, offer.commit
        protected = [
            "pyproject.toml",
            "uv.lock",
            "scripts/start-mcp.sh",
            str(PACKAGE / "__init__.py"),
            str(PACKAGE / "desktop_setup.py"),
        ]
        require(
            not git(self.root, "diff", "--name-only", old, new, "--", *protected),
            "setup_change_required",
        )
        require(
            not git(self.root, "diff", "--cached", "--name-only", "HEAD")
            and not git(self.root, "diff", "--name-only", old, "--", *protected, str(PACKAGE))
            and not git(
                self.root, "ls-files", "--others", "--exclude-standard", "--", str(PACKAGE)
            ),
            "local_edits",
        )
        before, after = self.snapshot(old), self.snapshot(new)
        for path in before:
            require(
                path.resolve() == path and path.is_file() and path.read_bytes() == before[path],
                "local_edits",
            )
        replace(self.pending, f"{old} {new}\n".encode())
        try:
            for path, data in after.items():
                if data != before[path]:
                    require(path.read_bytes() == before[path], "local_edits")
                    replace(path, data)
            probe(self.root, self.provider)
            require(all(p.read_bytes() == data for p, data in after.items()), "local_edits")
            replace(self.state, f"{offer.tag} {new}\n".encode())
        except BaseException:
            self.recover()
            raise
        self.pending.unlink()

    def recover(self):
        require(self.pending.resolve() == self.pending, "invalid_record")
        old, new = self.pending.read_text().split()
        require(SHA.fullmatch(old) and SHA.fullmatch(new), "invalid_record")
        current = self.installed()
        require(current in (old, new), "recovery_required")
        before, after = self.snapshot(old), self.snapshot(new)
        for path in before:
            require(
                path.resolve() == path and path.read_bytes() in (before[path], after[path]),
                "recovery_required",
            )
        for path, data in (before if current == old else after).items():
            if path.read_bytes() != data:
                replace(path, data)
        self.pending.unlink()


def safe_call(function, *args):
    try:
        return function(*args)
    except BlockingIOError:
        return {"status": "held", "reason": "busy"}
    except Hold as exc:
        return {"status": "held", "reason": str(exc)}
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        subprocess.SubprocessError,
    ):
        return {"status": "held", "reason": "verification_failed"}
