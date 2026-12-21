"""一時 Git リポジトリで、承認した更新だけが適用され、失敗時に元の状態を守れるか調べる。

GitHub のリリース情報・公式タグ・互換性表と fetch はテスト用の応答に置き換える。
ローカルの Git 操作、ファイル置換、MCP の呼び出し、正常系の別プロセス診断は実行する。
実際の通信、API キー、音声モデルは使わない。
"""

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
    """旧バージョンを導入済みで、使用中の SKILL が新版にも対応する環境を毎回作る。"""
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
        """テスト専用リポジトリで Git を実行して標準出力を返す。"""
        return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

    git("init", "-q")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.invalid")
    git("config", "commit.gpgsign", "false")
    git("remote", "add", "origin", u.ORIGIN)
    tags = {}

    def commit(tag):
        """テスト用のバージョンを作り、公式タグの応答に使うコミットIDを返す。"""
        git("add", ".")
        git("commit", "-qm", tag)
        git("tag", tag)
        tags[tag] = git("rev-parse", "HEAD")
        return tags[tag]

    # 0.9 → 0.10 は文字列順と数値順が逆になる。更新対象のコードとカードに加え、
    # 対象外の README も変更し、上書きする範囲を区別できるようにする。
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
        """取得元とタグを検査して fetch を記録し、通信不要の Git 操作は実行する。"""
        if args[0] == "fetch":
            calls.append(args)
            assert args[-2:] == (u.ORIGIN, f"refs/tags/{NEW}:refs/tags/{NEW}")
            return b""  # 必要なタグとファイルは一時リポジトリに作成済み。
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
    """更新ツールの引数制限、確認時の無変更、適用後の再起動待ちと診断を確かめる。"""
    async def run():
        """stdio 用のツールをメモリ内の MCP 接続から呼び、同じセッションで適用前後を比べる。"""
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
                """正常な MCP 応答から判定結果の JSON を取り出す。"""
                result = await client.call_tool(name, args)
                assert not result.isError
                return json.loads(result.content[0].text)

            # 任意の取得元や実行内容は指定できず、拒否時にも入力値が応答に混ざらない。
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
            # ディスク上の更新が済んでも、起動中のプロセスは古いコードを使っている。
            again = await call("check_for_updates", skill_revision=site.old)
            assert again["installed_version"] == NEW and again["running_version"] == OLD
            assert again["status"] == "restart_pending"

    asyncio.run(run())
    assert site.card.read_text() == "updated"
    assert (site.root / "README.md").read_text() == "original"
    assert site.git("rev-parse", "HEAD") == site.old
    assert not site.update.pending.exists()
    # 再起動に相当する新しい Updater は、HEAD が古くても導入記録から新版を認識する。
    restarted = u.Updater(site.root, "wayu")
    assert restarted.check(site.old)["status"] == "current"


@pytest.mark.parametrize(
    "case",
    [
        # 承認なし、事前確認なし、承認した ID の不一致、期限切れ、確認後のタグの移動。
        "decline",
        "no_check",
        "stale",
        "expired",
        "moved",
        # バージョン固定中、開発ブランチでの作業中、公式情報の取得失敗。
        "pinned",
        "branch",
        "offline",
        # 互換性表に記載なし、互換と非互換の重複、不正なタグ、正式公開前のリリース。
        "unknown",
        "conflict",
        "invalid",
        "prerelease",
    ],
)
def test_no_fetch_when_approval_or_compatibility_is_missing(site, case, monkeypatch):
    """更新条件が1つでも欠けると、取得・カードの置換・導入記録の作成をすべて見送ることを確かめる。"""
    updater = site.update
    if case == "offline":

        def fail(url):
            """通信失敗を再現し、例外の詳細が応答に漏れないか調べるための文字列を含める。"""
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
    # 事前確認後に条件を変え、承認済みでも適用直前の再検証で止まることを確認する。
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
    """旧 SKILL が非互換なら、端末が伝えた ZIP のコミットIDと更新先が一致する場合だけ取得する。"""
    site.matrix[OLD] = {"compatible": [OLD], "incompatible": [NEW]}
    site.matrix[NEW] = {"compatible": [NEW], "incompatible": []}
    # ZIP 未準備、旧 ZIP、新 ZIP の順に試す。適用を試すたびに候補を確認し直す。
    for prepared in (None, site.old, site.new):
        assert site.update.check(site.old)["requires_skill_update"]
        result = u.safe_call(site.update.apply, NEW, site.new, True, prepared)
        assert result["status"] == ("restart_pending" if prepared == site.new else "held")
    assert len(site.calls) == 1


@pytest.mark.parametrize("case", ["edited", "staged", "extra", "dependency", "diagnostic", "busy"])
def test_protect_existing_files_and_rollback(site, case, monkeypatch):
    """更新を保留した理由と、元のカードが残り、未完了記録も導入記録も残らないことを調べる。"""
    # 未ステージの編集、ステージ済みの編集、未追跡の新規ファイルを区別する。
    if case == "edited":
        site.card.write_text("my edit")
    if case == "staged":
        site.card.write_text("staged")
        site.git("add", ".")
    if case == "extra":
        (site.card.parent / "extra.py").touch()
    if case == "dependency":
        # 利用者の編集と区別するため、更新先のコミットで依存関係を変更する。
        site.git("checkout", "--detach", "-q", site.new)
        (site.root / "uv.lock").write_text("changed")
        site.git("commit", "-qam", "dependency")
        site.new = site.tags[NEW] = site.git("rev-parse", "HEAD")
        site.git("tag", "-f", NEW)
        site.git("checkout", "--detach", "-q", site.old)
    if case == "diagnostic":

        def fail(root, provider):
            """置換済みであることを確認してから診断を失敗させ、復旧処理を通す。"""
            assert site.card.read_text() == "updated"
            raise u.Hold("diagnostic_failed")

        monkeypatch.setattr(u, "probe", fail)

    original = site.card.read_bytes()
    site.update.check(site.old)

    def apply():
        """確認済みの候補を承認し、MCP に返す保留理由を取得する。"""
        return u.safe_call(site.update.apply, NEW, site.new, True, None)

    if case == "busy":
        # 他の音声生成が共有ロックを保持している状況を再現する。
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
    """カード置換後、導入記録の確定前に中断した場合、次回の起動で元に戻ることを確かめる。"""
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
    """MCP だけ更新済みなら旧 SKILL に更新を求め、新 SKILL では更新不要と判定する。"""
    site.matrix[OLD] = {"compatible": [OLD], "incompatible": [NEW]}
    site.matrix[NEW] = {"compatible": [NEW], "incompatible": []}
    site.git("checkout", "--detach", "-q", site.new)
    restarted = u.Updater(site.root, "wayu")
    assert restarted.check(site.old)["status"] == "skill_update_required"
    assert restarted.check(site.new)["status"] == "current"
    assert restarted.offer is None


def test_tag_resolution_and_duplicate_metadata(monkeypatch):
    """注釈付きタグの参照先を選ぶことと、同名キーを含む JSON を拒否することを確かめる。"""
    tag, commit = "a" * 40, "b" * 40
    refs = f"{tag}\trefs/tags/{NEW}\n{commit}\trefs/tags/{NEW}^{{}}\n"
    monkeypatch.setattr(u, "git", lambda *args: refs.encode())
    assert u.official_tags() == {NEW: commit}
    with pytest.raises(u.Hold, match="invalid_metadata"):
        json.loads('{"x": 1, "x": 2}', object_pairs_hook=u.unique)


def test_two_processes_cannot_apply_the_same_decision(site):
    """2つの Updater で別プロセスを模擬し、先に一方が更新したら他方に再確認を求める。"""
    second = u.Updater(site.root, "wayu")
    for app in (site.update, second):
        assert app.check(site.old)["status"] == "available"
    assert site.update.apply(NEW, site.new, True, None)["status"] == "restart_pending"
    assert u.safe_call(second.apply, NEW, site.new, True, None)["reason"] == "recheck"
    assert len(site.calls) == 1


def test_protect_local_edits_during_crash_recovery(site):
    """中断後のカードが新旧どちらとも異なる場合、復旧を止めて利用者の編集を残す。"""
    site.update.pending.write_text(f"{site.old} {site.new}\n")
    site.card.write_text("user edit")
    with pytest.raises(u.Hold, match="recovery_required"):
        site.update.recover()
    assert site.card.read_text() == "user edit"


def test_unsupported_origin_does_not_receive_any_network_request(site, monkeypatch):
    """origin が公式と異なる場合、リリース情報を要求する前に確認を打ち切る。"""
    site.git("remote", "set-url", "origin", "https://example.invalid/test.git")
    monkeypatch.setattr(u, "read_json", lambda _: pytest.fail("unexpected request"))
    assert u.safe_call(site.update.check, site.old)["reason"] == "unsupported_origin"


def test_consecutive_upgrades_use_installed_record_instead_of_head(site, monkeypatch):
    """HEAD が初期のままでも、導入記録を基準に2回目の更新ができることを確かめる。"""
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
    # 3つ目のコミットは作成済み。ここでは2回目の更新元の判定とファイル置換を検証する。
    monkeypatch.setattr(restarted, "fetch", lambda offer: None)
    assert restarted.check(site.old)["installed_version"] == NEW
    assert restarted.apply(tag, candidate, True, None)["status"] == "restart_pending"
    assert site.card.read_text() == "third"
    assert site.git("rev-parse", "HEAD") == site.old
