"""互換性一覧に矛盾がなく、配布ZIPが指定した入力から再現できることをテストする。

CompatibilityTest は compatibility.json の各SKILLに同じ本体タグが重複していないことを求める。
SkillBundleTest は同じ入力から作った配布ZIPがバイト単位で一致し、展開した3つのSKILLの
相対リンクがそれぞれのSKILL内のファイルを指すことを求める。
どちらも標準ライブラリだけで実行できる。MCPの起動や音声生成は行わない。
"""

import hashlib
import importlib.util
import json
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

# テストの実行場所にかかわらず、このリポジトリの互換性一覧とビルドスクリプトを使う。
ROOT = Path(__file__).resolve().parents[1]
# 配布に使う build() を直接呼び出し、CLIの引数解析や既定のdistへの出力を避ける。
spec = importlib.util.spec_from_file_location(
    "build_skill_bundle", ROOT / "scripts/build_skill_bundle.py"
)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class CompatibilityTest(unittest.TestCase):
    """compatibility.json で、各SKILLとMCP本体の組み合わせに矛盾する判定がないことを検査する。

    例として、SKILL v1.0.0 の compatible に本体 v1.1.0 が1回だけあり、
    incompatible にはなければ、その組み合わせは合格する。両方にある場合は失敗する。
    どちらにもない組み合わせは未検証として許容する。同じタグ同士でも互換とは推定しない。

    ここで検査するのは記録の形式と整合性に限る。実際にSKILL v1.0.0の指示で本体v1.1.0が
    動作するかは、対象のリリースを使った別の動作試験で判定する。
    """

    # 安定リリースの vX.Y.Z 形式。v0.1.0 は有効だが、v01.0.0 や v1.0.0-rc1 は対象外。
    TAG = r"^v(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}\Z"

    def setUp(self):
        """compatibility.json が空でないJSONオブジェクトで、各階層のキーが一意であることを求める。"""

        def unique(pairs):
            # 最上位で同じSKILLタグを2回書いた場合も、1つのSKILL内で同じ分類名を
            # 2回書いた場合も失敗とする。別々のSKILLに同じ分類名を使うことは許容する。
            self.assertEqual(len(pairs), len(dict(pairs)), "同じキーを重複して定義できません")
            return dict(pairs)

        text = (ROOT / "compatibility.json").read_text(encoding="utf-8")
        self.data = json.loads(text, object_pairs_hook=unique)
        self.assertIsInstance(self.data, dict)
        # 最上位が空の {} では検査対象が1件もないため、少なくとも1つのSKILLタグを必須とする。
        self.assertTrue(self.data, "少なくとも1つのSKILLを記録してください")

    def test_compatibility_rows_use_release_tags_and_two_lists(self):
        """SKILLタグと本体タグはどちらも vX.Y.Z 形式で、各数字に不要な先頭の0がないこと。

        SKILLごとのキーは compatible と incompatible の2つだけとする。
        どちらの値も本体タグの配列とし、該当する本体がない分類には空配列を許容する。
        """
        for skill, row in self.data.items():
            with self.subTest(skill=skill):
                self.assertRegex(skill, self.TAG)
                self.assertIsInstance(row, dict)
                # 本体が未登録でも分類キーの省略は不可。想定外の分類名を追加した場合も失敗する。
                self.assertEqual(set(row), {"compatible", "incompatible"})
                for releases in row.values():
                    self.assertIsInstance(releases, list)
                    for version in releases:
                        # 後から公開された本体も登録できるため、SKILLと同じタグである必要はない。
                        self.assertRegex(version, self.TAG)

    def test_each_skill_mcp_pair_has_only_one_result(self):
        """同じ組み合わせの重複記載と、互換・非互換への二重登録を検出する。

        未確認の組み合わせは両方の配列から省く。すべての組み合わせの記載は要求しない。
        """
        for skill, row in self.data.items():
            with self.subTest(skill=skill):
                # 同じ本体タグが別のSKILLの行にも登場することは許容する。
                seen = set()
                # 1つのSKILLの行では、同じ本体タグは両配列を通じて最大1回だけ記載できる。
                for releases in row.values():
                    for version in releases:
                        self.assertNotIn(version, seen, f"{skill} と本体 {version} の判定が重複")
                        seen.add(version)


class SkillBundleTest(unittest.TestCase):
    """各テスト専用の一時ディレクトリを出力先とし、実際のSKILLのインストール先には触れない。"""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_release_is_reproducible_and_self_contained(self):
        """同じ原本とコミットIDで作った2つの配布ZIPが、出力先を変えてもバイト単位で一致すること。

        配布時はGitHub Actionsが原本のコミットIDを revision に渡す。ここでは実在する
        コミットを参照せず、小文字の16進数40桁のテスト値を使って次の条件を検査する。

        - 一時ディレクトリの one/ と two/ に作る language-drill-skills.zip が同一で、
          各 .zip.sha256 の全文が、ZIPから計算したSHA-256、空白2個、ZIP名、改行の順に一致する。
        - ZIP内のファイルにCRCやヘッダーのエラーがなく、全パスが language-drill-skills/ で
          始まり、親を指す .. を含まない。直下には指定の3つのSKILLだけがある。
        - 各SKILLの SKILL.md にフォルダ名と同じ name があり、references/mcp-commit.txt の
          全文が revision と末尾の改行に一致する。Markdownの相対リンク先はそのSKILL内のファイルである。
        - セットアップ用と接続管理用の各 scripts/ に check_mcp.py、configure_tunnel.py、
          prepare_key_file.py、safe_diagnostics.py がある。
        """
        revision = "ab" * 20
        first, second = [
            builder.build(self.root / folder / "language-drill-skills.zip", revision=revision)
            for folder in ("one", "two")
        ]
        self.assertEqual(first.read_bytes(), second.read_bytes())
        # 2つの .zip.sha256 に記載された値は、ZIP全体から独立に計算したSHA-256と一致する必要がある。
        digest = hashlib.sha256(first.read_bytes()).hexdigest()
        for path in (first, second):
            self.assertEqual(
                path.with_suffix(".zip.sha256").read_text(), f"{digest}  {path.name}\n"
            )

        names = {
            "language-drill-setup",
            "language-drill-practice",
            "language-drill-manage-connection",
        }
        with zipfile.ZipFile(first) as archive:
            # 破損したファイルが1つでもあれば testzip() はその名前を返す。正常時だけ None になる。
            self.assertIsNone(archive.testzip())
            for name in archive.namelist():
                self.assertTrue(name.startswith("language-drill-skills/"))
                self.assertNotIn("..", Path(name).parts)
            self.assertEqual({Path(n).parts[1] for n in archive.namelist()}, names)
            archive.extractall(self.root / "extracted")

        for name in names:
            skill = self.root / "extracted/language-drill-skills" / name
            self.assertIn(f"name: {name}\n", (skill / "SKILL.md").read_text())
            self.assertEqual((skill / "references/mcp-commit.txt").read_text(), revision + "\n")
            # 他のSKILLへ出るリンクは、ZIP全体を展開したときにファイルが存在しても失敗とする。
            for doc in skill.rglob("*.md"):
                for link in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", doc.read_text()):
                    if "://" not in link:
                        target = (doc.parent / link).resolve()
                        self.assertTrue(target.is_relative_to(skill.resolve()) and target.is_file())
            # 学習用にはこの4ファイルの同梱を要求しない。
            if name != "language-drill-practice":
                for script in (
                    "check_mcp",
                    "configure_tunnel",
                    "prepare_key_file",
                    "safe_diagnostics",
                ):
                    self.assertTrue((skill / f"scripts/{script}.py").is_file())

    def test_local_build_does_not_claim_a_release_revision(self):
        """revision を省略して作った local.zip のどのSKILLにも mcp-commit.txt がないこと。

        開発用ZIPには未コミットの編集が含まれることがある。例えば、公開タグのコミットを
        チェックアウトしてSKILLを編集した後にHEADのIDを記録すると、更新ツールは編集後の
        SKILLを公開時のものと区別できず、公開時の互換性情報を使ってしまう。
        """
        with zipfile.ZipFile(builder.build(self.root / "local.zip")) as archive:
            self.assertFalse(any(n.endswith("mcp-commit.txt") for n in archive.namelist()))

    def test_invalid_revision_writes_nothing(self):
        """revision が小文字の16進数40桁でない場合は ValueError となり、出力先が空のままであること。

        許容する形式は 0〜9 と a〜f だけで構成した40文字。拒否する例として空文字、
        ブランチ名 main、a が39文字の値、a が40文字の末尾に改行を付けた値を渡す。
        各入力で build() が ValueError を送出し、全試行後にテスト用一時ディレクトリ直下に
        invalid.zip、invalid.zip.sha256 を含むファイルやディレクトリが一つも残らないことを求める。
        Git上にそのコミットが存在するかどうかはこのテストの対象外とする。
        """
        for value in ("", "main", "a" * 39, "a" * 40 + "\n"):
            with self.assertRaises(ValueError):
                builder.build(self.root / "invalid.zip", revision=value)
        self.assertEqual(list(self.root.iterdir()), [])
