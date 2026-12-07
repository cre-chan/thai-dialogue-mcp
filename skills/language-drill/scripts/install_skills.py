"""Install self-contained personal skills without changing MCP or application settings."""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

RESOURCES = {
    "language-drill-practice": ["drill.md"],
    "language-drill-setup": ["setup.md", "operations.md"],
    "language-drill-manage-connection": ["setup.md", "operations.md"],
}


def build_skills(source: Path) -> dict[str, dict[str, bytes]]:
    """Copy shared resources inside each installed skill so it can be loaded independently."""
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


def read_files(directory: Path) -> dict[str, bytes]:
    if not directory.is_dir() or any(p.is_symlink() for p in directory.rglob("*")):
        raise ValueError("既存SKILLは通常のディレクトリにしてください。")
    return {
        p.relative_to(directory).as_posix(): p.read_bytes()
        for p in directory.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }


def install(skills_dir: Path, source: Path, *, apply=False, update=False) -> dict:
    skills_dir = skills_dir.expanduser().resolve()
    packages = build_skills(source)
    changed = []
    for name, files in packages.items():
        target = skills_dir / name
        if target.is_symlink():
            raise ValueError("既存SKILLのシンボリックリンクは変更しません。")
        if target.exists() and read_files(target) == files:
            continue
        if target.exists() and not update:
            raise ValueError(f"{name}が存在します。更新には--updateを指定してください。")
        changed.append(name)
    result = {
        "status": "planned" if changed else "unchanged",
        "skills_dir": str(skills_dir),
        "changed": changed,
    }
    if not apply or not changed:
        return result
    skills_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(dir=skills_dir.parent, prefix=".language-drill-") as work:
        stage = Path(work)
        for name in changed:
            for relative, content in packages[name].items():
                path = stage / name / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
        for name in changed:
            target = skills_dir / name
            previous = None
            if target.exists():
                # Only hold the old directory during replacement; leave no saved old copy.
                previous = stage / "previous" / name
                previous.parent.mkdir(exist_ok=True)
                target.rename(previous)
            try:
                (stage / name).rename(target)
            except OSError:
                if previous:
                    previous.rename(target)
                raise
    result["status"] = "installed"
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="個人用SKILLをコピー（既定はプレビュー）")
    parser.add_argument("--skills-dir", type=Path, default=Path.home() / ".agents/skills")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument(
        "--update", action="store_true", help="既存SKILLを更新。旧コピーは保存しません"
    )
    parser.add_argument("--json", action="store_true", help="AI解析用の構造化出力")
    args = parser.parse_args()
    try:
        result = install(
            args.skills_dir,
            Path(__file__).resolve().parents[1],
            apply=args.apply,
            update=args.update,
        )
    except (OSError, ValueError) as exc:
        parser.exit(1, f"SKILLを保存できませんでした。{exc}\n")
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(
            {"planned": "保存予定", "installed": "保存完了", "unchanged": "変更なし"}[
                result["status"]
            ]
        )
        for name in result["changed"]:
            print(f"  {name}")
        print("保存後は、そのホストのChatGPT/CodexでSKILLの一覧を確認してください。")
        print("MCP設定・トンネル・APIキーは変更しません。")


if __name__ == "__main__":
    main()
