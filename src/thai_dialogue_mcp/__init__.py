"""MCPの起動時に中断した更新を復旧し、音声生成と更新の競合を防ぐ。"""

import os
from contextlib import contextmanager
from pathlib import Path

try:
    import fcntl
except ImportError:
    fcntl = None

ROOT = Path(__file__).resolve().parents[2]


# @contextmanager により with installation_lock(...) の中だけロックを保持する。
# yield で処理を呼び出し元に渡し、例外が起きても with を抜けるときに
# HEAD のファイルを閉じるので、OS がロックを解放する。
@contextmanager
def installation_lock(root, *, exclusive, wait=False):
    """同じ導入先を使うローカルとSecure MCP Tunnelのプロセス間で処理を調整する。

    音声生成や起動時の読み取りは共有ロック、上書きと復旧は排他ロックを使う。
    排他ロックを取れないときは通常すぐに失敗し、復旧時だけ wait=True で待つ。
    """
    # ロックを使えない環境でも音声生成は許可し、上書きと復旧は拒否する。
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
    """起動中の更新を検出するため、導入記録の内容をバイト列で返す。

    初回更新までは Git の HEAD を使う。Git 管理外または読み取り失敗時は None を返す。
    """
    directory = ROOT / ".git"
    if not directory.is_dir():
        return None
    state = directory / "thai-dialogue-installed"
    try:
        return (state if state.exists() else directory / "HEAD").read_bytes()
    except OSError:
        return None


# 更新後の診断は親が排他ロックを持ったまま子プロセスで実行する。
# 子が同じロックを待つと親も診断の完了を待ち続けるため、起動時の復旧を省く。
PROBING = os.environ.get("THAI_MCP_PROBE") == "1"


def startup():
    """サーバーを読み込む前に未完了の更新を復旧し、起動時の導入状態を返す。

    診断用の子プロセスと Git 管理外の環境では復旧せず、None を返す。
    """
    if PROBING or not (ROOT / ".git").is_dir():
        return None
    # 更新中にも新旧のコミットIDを記したファイルが存在する。
    # 更新処理の終了を待ち、まだ記録が残っている場合に限って復旧する。
    if (ROOT / ".git/thai-dialogue-pending").is_file():
        with installation_lock(ROOT, exclusive=True, wait=True):
            if (ROOT / ".git/thai-dialogue-pending").is_file():
                import runpy

                # 復旧前に読み込んだ updater を復旧後のサーバーで使い回さない。
                updater = runpy.run_module("thai_dialogue_mcp.updater", alter_sys=True)["Updater"]
                updater(ROOT, None).recover()
    with installation_lock(ROOT, exclusive=False):
        return installation_id()


# 更新対象のモジュールを読み込む前に記録し、ツール登録時に再び照合する。
STARTED = startup()
