"""個人用 stdio サーバーの更新候補を確認し、承認されたファイルを上書きする。

確認時は導入済みの MCP と SKILL のコミットIDから公式タグを特定し、最新の
安定リリースとの互換性を調べる。互換性が不明な場合は更新を提案しない。
適用時は承認されたタグとコミットIDを再照合し、専用の Git 作業ツリーで
対象ファイルだけを置換する。診断が成功するまで導入記録を確定しない。
"""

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
# 自動で置換できるのはこの6ファイルだけ。起動処理や依存関係の変更は再セットアップが必要。
FILES = ("audio.py", "catalog.py", "providers.py", "server.py", "updater.py", "player.html")
TAG = re.compile(r"v(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")
SHA = re.compile("[a-f0-9]{40}")


class Hold(Exception):
    """更新を保留した理由を、MCP に返せる固定のコードで伝える。"""


def require(condition, reason):
    """条件を満たさない場合は reason を付けて以降の処理を止める。"""
    if not condition:
        raise Hold(reason)


def version(tag):
    """安定版のタグだけを受け付け、v0.10.0 を (0, 10, 0) のように数値で比較できる形にする。"""
    require(isinstance(tag, str) and TAG.fullmatch(tag), "invalid_release")
    return tuple(map(int, tag[1:].split(".")))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """公式の情報取得先から別の URL への転送を拒否する。"""

    def redirect_request(self, *args):
        """転送先にリクエストを送る前に確認を打ち切る。"""
        raise Hold("redirect")


def unique(items):
    """JSON の同名キーによる値の上書きを防ぎ、重複がない場合だけ辞書を返す。"""
    require(len(dict(items)) == len(items), "invalid_metadata")
    return dict(items)


def read_json(url):
    """リリース情報または互換性表を読み取る。転送、100万バイト超、重複キーは拒否する。"""
    with urllib.request.build_opener(NoRedirect).open(url, timeout=4) as response:
        raw = response.read(1_000_001)
    require(len(raw) <= 1_000_000, "invalid_metadata")
    return json.loads(raw, object_pairs_hook=unique)


def git(root, *args, timeout=5):
    """指定ディレクトリで Git を非対話実行し、成功した場合だけ標準出力をバイト列で返す。"""
    # API キーや認証用プログラムの指定を引き継がず、通信は HTTPS に限定する。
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
    """公式タグ名からコミットIDを引ける辞書を返す。"""
    refs = {}
    for line in git("/", "ls-remote", "--tags", ORIGIN).decode().splitlines():
        sha, ref = line.split()
        tag = ref.removeprefix("refs/tags/")
        if TAG.fullmatch(tag.removesuffix("^{}")) and SHA.fullmatch(sha):
            refs[tag] = sha
    # 注釈付きタグではタグ自体の ID と参照先が異なるので、^{} が示す参照先を優先する。
    return {t: refs.get(t + "^{}", sha) for t, sha in refs.items() if TAG.fullmatch(t)}


def identify(tags, sha):
    """コミットIDに対応する公式タグが1件だけなら、その名前を返す。"""
    matches = [tag for tag, commit in tags.items() if commit == sha]
    require(len(matches) == 1, "unknown_version")
    return matches[0]


def compatible(matrix, skill, target):
    """SKILL の行で対象 MCP が compatible なら True、incompatible なら False を返す。

    記載がない組み合わせは判定不能として保留する。同じタグが同一の一覧に複数回
    現れる場合や、両方の一覧に現れる場合も、表を信用できないため保留する。
    """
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
    """確認時点の MCP・SKILL のコミットID、更新先のタグ・ID、SKILL 更新の要否を保持する。"""

    installed: str
    skill: str
    tag: str
    commit: str
    needs_skills: bool


def replace(path, data):
    """同じディレクトリに書き終えた一時ファイルで、対象を1ファイルずつ置き換える。"""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(data)
            tmp.close()
            if path.is_file():
                os.chmod(tmp.name, path.stat().st_mode & 0o777)
                # サイズと更新秒が同じでも Python が古いバイトコードを再利用しないようにする。
                if int(path.stat().st_mtime) == int(os.stat(tmp.name).st_mtime):
                    os.utime(tmp.name, (time.time(), path.stat().st_mtime + 1))
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def probe(root, provider):
    """更新後のコードを別の Python で起動し、4ツールの存在と既定の合成方式を確認する。

    メモリ内の MCP 接続で一覧を取得する。実モデルや外部 API は使わず、
    起動失敗、ツールの不足、方式の不一致、20秒のタイムアウト時は復旧を促す。
    """
    code = """
import asyncio, json, sys
sys.path.insert(0, 'src')
from thai_dialogue_mcp.server import create_server
from mcp.shared.memory import create_connected_server_and_client_session
async def check():
    '''更新後のサーバーでツール一覧と list_tts_providers の応答を検証する。'''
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
    """1つの導入先について、更新候補の確認から適用・復旧までを管理する。"""

    def __init__(self, root, provider):
        """導入先と診断用の合成方式を受け取り、起動時のコミットIDを記録する。"""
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
        """導入済みのコミットIDを返す。上書き更新で HEAD は動かないため導入記録を優先する。"""
        if self.state.is_file():
            return (self.state.read_text().strip().split() or [""])[-1]
        return (self.root / ".git/HEAD").read_text().strip()

    def local(self):
        """公式の専用 Git 作業ツリーかを通信前に確認し、導入済みのコミットIDを返す。

        ロック不可、.git のリンク、復旧待ち、バージョン固定、ブランチ上の開発環境、
        公式と異なる取得元、形式が不正な導入記録では更新を保留する。
        """
        require(
            fcntl
            and (self.root / ".git").is_dir()
            and (self.root / ".git").resolve() == self.root / ".git",
            "unsupported_installation",
        )
        require(not self.pending.exists(), "recovery_required")
        require(not (self.root / ".git/thai-dialogue-pinned").exists(), "pinned")
        require(SHA.fullmatch((self.root / ".git/HEAD").read_text().strip()), "development")
        # origin に加え、Git の URL 置換設定を適用した後の取得先も照合する。
        require(
            git(self.root, "remote", "get-url", "origin").decode().strip() == ORIGIN
            and git(self.root, "ls-remote", "--get-url", ORIGIN).decode().strip() == ORIGIN,
            "unsupported_origin",
        )
        current = self.installed()
        require(SHA.fullmatch(current), "invalid_record")
        return current

    def inspect(self, skill_revision):
        """SKILL のコミットIDと公式の最新安定リリースを照合し、(判定結果, 更新候補) を返す。

        MCP の上書きが不要なときや再起動待ちのとき、候補は None になる。
        """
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
        # 別プロセスも同じ導入先を更新できる。実行中のコードが古ければ再起動を優先する。
        if current != self.running:
            return dict(info, status="restart_pending"), None
        # 最新リリースが導入済みのものより古くても、ダウングレードは提案しない。
        if version(installed) > version(tag):
            return dict(info, status="current"), None
        matrix = read_json(MATRIX)
        require(isinstance(matrix, dict), "invalid_metadata")
        needs_skills = not compatible(matrix, skill, tag)
        if installed == tag and not needs_skills:
            return dict(info, status="current"), None
        if needs_skills:
            # 現在の SKILL が明示的に非互換なら、更新先と同じタグの SKILL が
            # 現在より新しく、かつ互換性表でも利用可能な場合だけ同時更新を提案する。
            require(
                compatible(matrix, tag, tag) and version(tag) > version(skill),
                "unknown_compatibility",
            )
        if installed == tag:
            return dict(info, status="skill_update_required", requires_skill_update=True), None
        offer = Offer(current, skill_revision, tag, tags[tag], needs_skills)
        return dict(info, status="available", requires_skill_update=needs_skills), offer

    def check(self, skill_revision):
        """前の候補を無効にし、今回の候補と確認時刻だけをメモリに残して判定結果を返す。"""
        with self.mutex:
            self.offer = None
            info, offer = self.inspect(skill_revision)
            if offer:
                self.offer = (offer, time.monotonic())
            return info

    def apply(self, approved_version, approved_commit, confirmed, prepared_skill_revision):
        """承認された候補を再検証して上書きし、成功時は再起動待ちの状態を返す。

        クライアントが明示的な承認を報告し、確認から10分未満で、タグとコミットIDが
        一致する場合だけ進む。SKILL の同時更新時は端末側で検証済みの ZIP の
        コミットIDも照合する。ここではユーザーとの会話や ZIP 自体は検証できない。
        """
        with self.mutex:
            # 途中で保留になっても同じ候補で再試行できないよう、検証前に取り出す。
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
            # 承認を待つ間にタグや互換性の判定が変わっていれば、再確認を求める。
            _, fresh = self.inspect(offer.skill)
            require(offer == fresh, "recheck")
            require(
                os.access(self.root / PACKAGE, os.W_OK) and os.access(self.state.parent, os.W_OK),
                "not_writable",
            )
            self.fetch(offer)
            with installation_lock(self.root, exclusive=True):
                # 取得中に別プロセスが更新を済ませていないことを、上書き直前に確かめる。
                require(self.local() == offer.installed, "recheck")
                self.install(offer)
            return {
                "status": "restart_pending",
                "installed_version": offer.tag,
                "requires_skill_update": offer.needs_skills,
            }

    def fetch(self, offer):
        """公式タグを取得し、承認したコミットと一致し、導入済みのコミットを祖先に持つか調べる。"""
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
        """パッケージのファイル一覧とモードが想定どおりなら、置換対象のパスと内容を返す。"""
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
        """利用者の編集やセットアップ変更がなければ置換し、診断と内容の照合後に確定する。"""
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
        # ステージ済みの変更、保護対象やパッケージの編集、パッケージ内の未追跡ファイルを守る。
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
        # 最初の置換前に新旧の ID を残す。中断しても Git から復旧用の内容を取得できる。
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
        """導入記録の確定前なら旧版に戻し、確定後なら新版に揃える。

        記録が不正な場合や、新旧いずれとも異なる内容のファイルがある場合は、
        利用者の変更を守るため、どのファイルも書き換えずに復旧を止める。
        """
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
    """確認・適用の結果を返し、想定内の失敗は生の例外を含まない保留理由に変換する。"""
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
