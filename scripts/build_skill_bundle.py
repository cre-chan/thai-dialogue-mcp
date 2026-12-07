"""Build the personal-use ZIP. No runtime dependencies, models or credentials are bundled."""

from __future__ import annotations

import importlib.util
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "skills/language-drill"
OUTPUT = BUNDLE / "download/language-drill-skills.zip"


def build(output: Path = OUTPUT) -> Path:
    spec = importlib.util.spec_from_file_location(
        "install_skills", BUNDLE / "scripts/install_skills.py"
    )
    installer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)
    files = {}
    for name, resources in installer.build_skills(BUNDLE).items():
        for relative, content in resources.items():
            files[f"language-drill-skills/{name}/{relative}"] = content
    files["language-drill-skills/Install.applescript"] = (
        BUNDLE / "Install.applescript"
    ).read_bytes()
    files["language-drill-skills/はじめに.txt"] = (
        "Install.applescriptをダブルクリックし、スクリプトエディタの実行（▶）を押してください。\n"
        "展開したlanguage-drill-skillsフォルダを選び、インストール／更新を押します。\n"
        "ChatGPT/Codexでlanguage-drill-setupを選び、このMacでセットアップして、と依頼します。\n"
        "同名SKILLは更新します。バックアップは作りません。キーやMCP設定は変更しません。\n"
        "削除は ~/.agents/skills/ のlanguage-drill-で始まる3フォルダだけをゴミ箱へ移してください。\n"
    ).encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in sorted(files.items()):
            info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, content)
    return output


if __name__ == "__main__":
    print(build())
