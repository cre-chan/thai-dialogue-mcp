"""Exercise release packaging with the standard library alone."""

import hashlib
import importlib.util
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


class SkillBundleTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_release_is_reproducible_and_self_contained(self):
        # 同じ原本とコミットから出力先を変えても、同一のZIPと正しいチェックサムが得られることを確認する。
        revision = "ab" * 20
        first, second = [
            builder.build(self.root / folder / "language-drill-skills.zip", revision=revision)
            for folder in ("one", "two")
        ]
        self.assertEqual(first.read_bytes(), second.read_bytes())
        digest = hashlib.sha256(first.read_bytes()).hexdigest()
        for path in (first, second):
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
            self.assertIsNone(archive.testzip())
            for name in archive.namelist():
                self.assertTrue(name.startswith("language-drill-skills/"))
                self.assertNotIn("..", Path(name).parts)
            self.assertEqual({Path(n).parts[1] for n in archive.namelist()}, names)
            archive.extractall(self.root / "extracted")

        # 単独で導入できるよう、各SKILL内にMCPのコミットID、参照資料、必要な補助スクリプトが揃うことを確認する。
        for name in names:
            skill = self.root / "extracted/language-drill-skills" / name
            self.assertIn(f"name: {name}\n", (skill / "SKILL.md").read_text())
            self.assertEqual((skill / "references/mcp-commit.txt").read_text(), revision + "\n")
            for doc in skill.rglob("*.md"):
                for link in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", doc.read_text()):
                    if "://" not in link:
                        target = (doc.parent / link).resolve()
                        self.assertTrue(target.is_relative_to(skill.resolve()) and target.is_file())
            if name != "language-drill-practice":
                for script in (
                    "check_mcp",
                    "configure_tunnel",
                    "prepare_key_file",
                    "safe_diagnostics",
                ):
                    self.assertTrue((skill / f"scripts/{script}.py").is_file())

    def test_local_build_does_not_claim_a_release_revision(self):
        # コミット未指定の開発用ZIPで、導入するMCPの版が誤って固定されるのを防ぐ。
        with zipfile.ZipFile(builder.build(self.root / "local.zip")) as archive:
            self.assertFalse(any(n.endswith("mcp-commit.txt") for n in archive.namelist()))

    def test_invalid_revision_writes_nothing(self):
        # 不正な形式のコミットIDを拒否し、誤配布につながるZIPやチェックサムを残さないことを確認する。
        for value in ("", "main", "a" * 39, "a" * 40 + "\n"):
            with self.assertRaises(ValueError):
                builder.build(self.root / "invalid.zip", revision=value)
        self.assertEqual(list(self.root.iterdir()), [])
