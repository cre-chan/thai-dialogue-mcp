"""Build the personal-use ZIP. No runtime dependencies, models or credentials are bundled."""

from __future__ import annotations

import argparse
import hashlib
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "skills/language-drill"
OUTPUT = ROOT / "dist/language-drill-skills.zip"
RESOURCES = {
    "language-drill-practice": ["drill.md"],
    "language-drill-setup": ["setup.md", "operations.md"],
    "language-drill-manage-connection": ["setup.md", "operations.md"],
}


def build_skills(source: Path) -> dict[str, dict[str, bytes]]:
    """Bundle shared resources inside each skill so it can be loaded independently.

    機能要件
        3つのSKILLごとに本文・参照資料・必要な補助スクリプトを集め、相対パスと内容の対応を返す。

    非機能要件
        各SKILLを単独で導入できるよう、原本を変更せずに参照先をSKILL内に収める。
        配布対象のファイル自体がシンボリックリンクの場合や、解決先が原本ディレクトリ外の場合は拒否する。
    """
    skills = {}
    for name, references in RESOURCES.items():
        paths = {"SKILL.md": source / name / "SKILL.md"}
        paths.update({f"references/{ref}": source / "references" / ref for ref in references})
        if name != "language-drill-practice":
            for script in (
                "check_mcp.py",
                "configure_tunnel.py",
                "safe_diagnostics.py",
                "prepare_key_file.py",
            ):
                paths[f"scripts/{script}"] = source / "scripts" / script
        for path in paths.values():
            if path.is_symlink() or not path.resolve().is_relative_to(source.resolve()):
                raise ValueError("SKILL外の参照・シンボリックリンクはコピーしません。")
        files = {relative: path.read_bytes() for relative, path in paths.items()}
        files["SKILL.md"] = files["SKILL.md"].replace(b"(../references/", b"(references/")
        skills[name] = files
    return skills


def build(output: Path = OUTPUT, *, revision: str | None = None) -> Path:
    """Build the skill ZIP and its SHA-256 checksum file.

    機能要件
        ZIPとSHA-256照合用ファイルを生成し、ZIPのパスを返す。
        配布時はGitHub Actionsが渡すコミットID（revision）を各SKILLの references/mcp-commit.txt に記録する。
        新規セットアップではこのIDを使い、SKILLと同じコミットのMCP本体を取得する。
        開発者が手元で revision を省略してビルドした場合、各SKILLの references/mcp-commit.txt は作らない。

    非機能要件
        同じ環境と入力で同一のZIPを再現できるよう、格納順・日時・ファイル権限を固定する。
        コミットIDが小文字の16進数40桁でない場合は、出力先に書き込む前に拒否する。
    """
    if revision is not None and not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Expected a full Git commit SHA")
    files = {}
    for name, resources in build_skills(BUNDLE).items():
        if revision is not None:
            resources["references/mcp-commit.txt"] = (revision + "\n").encode("ascii")
        for relative, content in resources.items():
            files[f"language-drill-skills/{name}/{relative}"] = content
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in sorted(files.items()):
            info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, content)
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    output.with_suffix(".zip.sha256").write_bytes(f"{digest}  {output.name}\n".encode())
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", help="Full MCP commit SHA for release builds")
    print(build(revision=parser.parse_args().revision))
