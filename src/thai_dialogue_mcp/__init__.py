"""Local Thai speech synthesis for MCP clients."""

import os
from contextlib import contextmanager
from pathlib import Path

try:
    import fcntl
except ImportError:
    fcntl = None

ROOT = Path(__file__).resolve().parents[2]


@contextmanager
def installation_lock(root, *, exclusive, wait=False):
    # Shared by all stdio processes using this checkout, including Tunnel children.
    if not fcntl or not (root / ".git").is_dir():
        if exclusive:
            raise OSError("unsupported_installation")
        yield
        return
    with (root / ".git/HEAD").open("rb") as stream:
        mode = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
        fcntl.flock(stream, mode | (fcntl.LOCK_NB if exclusive and not wait else 0))
        yield


def installation_id():
    directory = ROOT / ".git"
    if not directory.is_dir():
        return None
    state = directory / "thai-dialogue-installed"
    try:
        return (state if state.exists() else directory / "HEAD").read_bytes()
    except OSError:
        return None


# Record the installation before loading any replaceable modules. A diagnostic
# child is deliberately started while its parent holds the write lock.
PROBING = os.environ.get("THAI_MCP_PROBE") == "1"


def startup():
    if PROBING or not (ROOT / ".git").is_dir():
        return None
    # A killed writer leaves a two-commit journal. Recover before importing the
    # server, never from a read-only version check. A live writer owns this lock.
    if (ROOT / ".git/thai-dialogue-pending").is_file():
        with installation_lock(ROOT, exclusive=True, wait=True):
            if (ROOT / ".git/thai-dialogue-pending").is_file():
                import runpy

                # Do not retain a partially updated updater module after recovery.
                updater = runpy.run_module("thai_dialogue_mcp.updater", alter_sys=True)["Updater"]
                updater(ROOT, None).recover()
    with installation_lock(ROOT, exclusive=False):
        return installation_id()


STARTED = startup()
