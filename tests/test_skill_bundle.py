"""標準ライブラリだけで、互換性一覧の記載と配布ZIPの内容を検査する。

CompatibilityTest は公開するデータの形式と矛盾を検出する。実際のSKILLが特定のMCPで
動くかどうかは、リリースごとに手順・ツールの引数・応答を照合して別途確認する。
SkillBundleTest は同じ入力から同じZIPを作れることと、展開後に必要なファイルを確認する。
"""

import hashlib
import importlib.util
import json
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

# パッケージのインストールや sys.path の変更なしで、配布時と同じスクリプトを標準ライブラリだけでテストする。
# 実行時の作業ディレクトリに依存しないよう、このファイルの2階層上をリポジトリのルートとする。
ROOT = Path(__file__).resolve().parents[1]
# モジュール名とファイルの絶対パスから、読み込み方法を定義する。
spec = importlib.util.spec_from_file_location(
    "build_skill_bundle", ROOT / "scripts/build_skill_bundle.py"
)
# この時点ではスクリプトを実行せず、定義を受け取るモジュールを作る。
builder = importlib.util.module_from_spec(spec)
# モジュール内でスクリプトを実行し、CLIの引数処理を起動せずに builder.build() を呼べるようにする。
spec.loader.exec_module(builder)


class CompatibilityTest(unittest.TestCase):
    """実際に公開する compatibility.json を、SKILLと本体の組み合わせごとに調べる。"""

    # 安定リリースの vX.Y.Z 形式。v0.1.0 は有効だが、v01.0.0 や v1.0.0-rc1 は対象外。
    TAG = r"^v(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}\Z"

    def setUp(self):
        """辞書への変換で重複キーが失われる前に、全階層のキーを検査する。"""

        def unique(pairs):
            # 通常のjson.loadsでは後の値が前の値を上書きし、同じSKILLの記録が消えてしまう。
            self.assertEqual(len(pairs), len(dict(pairs)), "同じキーを重複して定義できません")
            return dict(pairs)

        text = (ROOT / "compatibility.json").read_text(encoding="utf-8")
        self.data = json.loads(text, object_pairs_hook=unique)
        self.assertIsInstance(self.data, dict)
        # 空の一覧だと、下のループで1件も確認せずに成功してしまう。
        self.assertTrue(self.data, "少なくとも1つのSKILLを記録してください")

    def test_compatibility_rows_use_release_tags_and_two_lists(self):
        """SKILLのタグごとに、互換・非互換の両方を本体タグの配列で記録しているか確認する。"""
        for skill, row in self.data.items():
            with self.subTest(skill=skill):
                self.assertRegex(skill, self.TAG)
                self.assertIsInstance(row, dict)
                # 確認例がない分類も空配列で表す。キーの書き忘れや綴り間違いは許容しない。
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
                # 同じ本体が複数のSKILLと互換になることはあるので、行ごとに記録をリセットする。
                seen = set()
                # 2つの配列でseenを共有することで、配列内の重複と配列間の矛盾を両方検出する。
                for releases in row.values():
                    for version in releases:
                        self.assertNotIn(version, seen, f"{skill} と本体 {version} の判定が重複")
                        seen.add(version)


class SkillBundleTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_release_is_reproducible_and_self_contained(self):
        """配布ZIPの再現性、チェックサム、各SKILL内のコミット記録と参照先を確認する。"""
        # 配布時はGitHub Actionsが、ZIPの作成に使ったリポジトリのコミットIDを revision に渡す。
        # ここでは実在するコミットを必要としないため、同じ形式の40桁のテスト値を使う。
        revision = "ab" * 20
        first, second = [
            builder.build(self.root / folder / "language-drill-skills.zip", revision=revision)
            for folder in ("one", "two")
        ]
        # one と two に出力したZIP全体をバイト単位で比較し、出力先によって中身が変わらないことを確認する。
        self.assertEqual(first.read_bytes(), second.read_bytes())
        # digest は、テスト側で1つ目のZIP全体から計算したSHA-256を16進数で表した文字列。
        # 2つのZIPは直前に一致を確認したので、両方の照合に同じ値を使える。
        digest = hashlib.sha256(first.read_bytes()).hexdigest()
        for path in (first, second):
            # 各ZIPの隣に生成された .zip.sha256 の全文を、digest・空白2個・ZIP名・改行と照合する。
            self.assertEqual(
                path.with_suffix(".zip.sha256").read_text(), f"{digest}  {path.name}\n"
            )

        # 展開前に、ZIPの破損、配布フォルダ外へのパス、対象の3つのSKILLの過不足を検出する。
        names = {
            "language-drill-setup",
            "language-drill-practice",
            "language-drill-manage-connection",
        }
        with zipfile.ZipFile(first) as archive:
            # testzip() は各ファイルのヘッダーとCRCを検査し、破損があれば最初の該当ファイル名を返す。
            # すべて正常な場合の戻り値 None を期待する。
            self.assertIsNone(archive.testzip())
            # 各パスが配布フォルダで始まり、親ディレクトリへ移動する「..」を含まないことを確認する。
            for name in archive.namelist():
                self.assertTrue(name.startswith("language-drill-skills/"))
                self.assertNotIn("..", Path(name).parts)
            # 配布フォルダ直下の名前を集合にして、予定した3つのSKILLに過不足がないか調べる。
            self.assertEqual({Path(n).parts[1] for n in archive.namelist()}, names)
            # 実際の導入先には触れず、一時フォルダの extracted に展開して、利用者が受け取るファイルを検査する。
            archive.extractall(self.root / "extracted")

        # 各SKILLのフォルダを単独で取り出しても必要なファイルが揃うか、3つを個別に調べる。
        for name in names:
            skill = self.root / "extracted/language-drill-skills" / name
            # フォルダ名と SKILL.md に記載された名前が一致することを確認する。
            self.assertIn(f"name: {name}\n", (skill / "SKILL.md").read_text())
            # この記録で配布元のSKILLを識別し、互換性一覧を参照する。
            # 3つのSKILLすべてに、ビルド時に渡したIDが改行付きで記録されていることを確認する。
            self.assertEqual((skill / "references/mcp-commit.txt").read_text(), revision + "\n")
            # Markdownの相対リンクが、他のSKILLや元のリポジトリに頼らず、このSKILL内の実ファイルを指すか調べる。
            for doc in skill.rglob("*.md"):
                for link in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", doc.read_text()):
                    if "://" not in link:
                        target = (doc.parent / link).resolve()
                        self.assertTrue(target.is_relative_to(skill.resolve()) and target.is_file())
            # セットアップ用と接続管理用には、学習用には不要な診断・トンネル設定・キー準備のスクリプトが必要。
            if name != "language-drill-practice":
                for script in (
                    "check_mcp",
                    "configure_tunnel",
                    "prepare_key_file",
                    "safe_diagnostics",
                ):
                    self.assertTrue((skill / f"scripts/{script}.py").is_file())

    def test_local_build_does_not_claim_a_release_revision(self):
        """開発用ZIPを特定リリースのSKILLと誤認させる記録がないことを確認する。"""
        # 開発者が手元で編集中のSKILLを試すため、--revision を付けずにZIPを作る場合を再現する。
        # 未コミットの変更を含むことがあり、現在のGitのコミットIDが作業内容と一致するとは限らない。
        # 配布元のコミットを誤認しないよう、どのSKILLにも mcp-commit.txt がないことを確認する。
        with zipfile.ZipFile(builder.build(self.root / "local.zip")) as archive:
            self.assertFalse(any(n.endswith("mcp-commit.txt") for n in archive.namelist()))

    def test_invalid_revision_writes_nothing(self):
        """不正なコミットIDを、ZIPやチェックサムを書き込む前に拒否することを確認する。"""
        # 不正な形式のコミットIDを拒否し、誤配布につながるZIPやチェックサムを残さないことを確認する。
        for value in ("", "main", "a" * 39, "a" * 40 + "\n"):
            with self.assertRaises(ValueError):
                builder.build(self.root / "invalid.zip", revision=value)
        self.assertEqual(list(self.root.iterdir()), [])
