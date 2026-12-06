"""Preview/install a private plugin copy without changing MCP servers or credentials."""

from __future__ import annotations

import argparse
import json
import re
import tempfile
from pathlib import Path
from uuid import uuid4

PLUGIN_NAME = "language-drill"


def json_bytes(value: dict) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def normalize_app_id(value: str) -> str:
    if not re.fullmatch(r"(?:plugin_)?asdk_app_[A-Za-z0-9_-]{8,128}", value):
        raise ValueError(
            "登録済みMCPのasdk_app_...またはplugin_asdk_app_... IDを指定してください。"
        )
    return value.removeprefix("plugin_")


def package_files(source: Path, app_id: str | None) -> dict[str, bytes]:
    """Include packaged instructions/code only; never copy a checkout, cache or key files."""
    files = {}
    paths = [source / "plugin.json", source / ".app.json", source / "README.md"]
    for directory, extension in (("skills", "*.md"), ("references", "*.md"), ("scripts", "*.py")):
        paths.extend((source / directory).rglob(extension))
    for path in paths:
        if path.is_symlink() or not path.resolve().is_relative_to(source.resolve()):
            raise ValueError("プラグイン内の外部参照・シンボリックリンクはコピーしません。")
        files[path.relative_to(source).as_posix()] = path.read_bytes()
    manifest = json.loads(files["plugin.json"])
    if manifest["name"] != PLUGIN_NAME:
        raise ValueError("プラグイン名が一致しません。")
    if app_id:
        files[".app.json"] = json_bytes({"apps": {"thai-dialogue": {"id": app_id}}})
    # Compatibility with local hosts that still discover the Codex manifest format.
    openai = manifest["extensions"]["com.openai"]
    compatibility = {
        "name": manifest["name"],
        "version": manifest["version"],
        "description": manifest["description"],
        "skills": "./skills/",
        "apps": openai["apps"],
        "interface": openai["interface"],
        "extensions": {"com.openai": {"onboardingSkill": openai["onboardingSkill"]}},
    }
    files[".codex-plugin/plugin.json"] = json_bytes(compatibility)
    return files


def prepare_marketplace(original: bytes, plugin_path: str) -> bytes:
    document = (
        json.loads(original)
        if original
        else {
            "name": "language-drill-personal",
            "interface": {"displayName": "個人用 言語ドリル"},
            "plugins": [],
        }
    )
    if (
        not isinstance(document, dict)
        or not isinstance(document.get("name"), str)
        or not isinstance(document.get("plugins"), list)
        or not all(isinstance(entry, dict) for entry in document["plugins"])
    ):
        raise TypeError("既存marketplaceのname/plugins形式を確認してください。")
    matches = [p for p in document["plugins"] if p.get("name") == PLUGIN_NAME]
    if len(matches) > 1:
        raise ValueError("language-drillのエントリが重複しています。変更は行いません。")
    if matches and matches[0].get("source") != {"source": "local", "path": plugin_path}:
        raise ValueError("別のlanguage-drill登録が存在します。既存の参照先を確認してください。")
    if matches:
        return original
    document["plugins"].append(
        {
            "name": PLUGIN_NAME,
            "source": {"source": "local", "path": plugin_path},
            "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
            "category": "Education",
        }
    )
    return json_bytes(document)


def install(user_dir: Path, source: Path, app_id: str | None, *, apply=False, update=False) -> dict:
    user_dir = user_dir.expanduser().resolve()
    target = user_dir / ".codex/plugins" / PLUGIN_NAME
    marketplace = user_dir / ".agents/plugins/marketplace.json"
    for path in (target, marketplace):
        if path.is_symlink() or not path.resolve().is_relative_to(user_dir):
            raise ValueError(
                "インストール先は指定ユーザーディレクトリ内の通常のパスにしてください。"
            )
    original = marketplace.read_bytes() if marketplace.exists() else b""
    relative = "./" + target.relative_to(user_dir).as_posix()
    updated = prepare_marketplace(original, relative)
    # On an update, keep the existing private MCP association unless explicitly changed.
    if app_id is None and (target / ".app.json").exists():
        apps = json.loads((target / ".app.json").read_bytes()).get("apps", {})
        if apps:
            if set(apps) != {"thai-dialogue"}:
                raise ValueError("既存のアプリ関連付けを確認してください。自動変更は行いません。")
            app_id = normalize_app_id(apps["thai-dialogue"]["id"])
    files = package_files(source, app_id)
    same = False
    if target.exists():
        if not target.is_dir() or any(p.is_symlink() for p in target.rglob("*")):
            raise ValueError("既存のプラグインは通常のディレクトリにしてください。")
        existing = {
            p.relative_to(target).as_posix(): p.read_bytes()
            for p in target.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts
        }
        same = existing == files
        if not same and not update:
            raise ValueError("個人コピーが存在します。更新には--updateを指定してください。")
    result = {
        "status": "unchanged" if same and original == updated else "planned",
        "plugin_path": str(target),
        "marketplace_path": str(marketplace),
        "mcp_associated": app_id is not None,
        "backups": [],
    }
    if not apply or result["status"] == "unchanged":
        return result
    # No writes before all source/config/conflict checks succeed.
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    marketplace.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".language-drill-") as scratch:
        stage = Path(scratch) / PLUGIN_NAME
        for relative_path, content in files.items():
            destination = stage / relative_path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content)
        if (marketplace.read_bytes() if marketplace.exists() else b"") != original:
            raise ValueError("marketplaceが実行中に変更されました。再実行してください。")
        backup = None
        if not same:
            if target.exists():
                backup = target.with_name(f"{PLUGIN_NAME}.backup-{uuid4().hex[:8]}")
                target.rename(backup)
                result["backups"].append(str(backup))
            try:
                stage.rename(target)
            except OSError:
                if backup:
                    backup.rename(target)
                raise
        if updated != original:
            if marketplace.exists():
                backup_file = marketplace.with_name(f"marketplace.json.backup-{uuid4().hex[:8]}")
                backup_file.write_bytes(original)
                backup_file.chmod(0o600)
                result["backups"].append(str(backup_file))
            staged_marketplace = Path(scratch) / "marketplace.json"
            staged_marketplace.write_bytes(updated)
            staged_marketplace.chmod(0o600)
            # Marketplace may live on a different filesystem from the plugin source.
            with tempfile.NamedTemporaryFile(dir=marketplace.parent, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(staged_marketplace.read_bytes())
            try:
                temporary.replace(marketplace)
            finally:
                temporary.unlink(missing_ok=True)
    result["status"] = "installed"
    return result


def main() -> None:
    parser = argparse.ArgumentParser(
        description="言語ドリルを個人marketplaceへ登録（既定はプレビュー）"
    )
    parser.add_argument("--user-dir", type=Path, default=Path.home())
    parser.add_argument("--mcp-app-id", help="登録済みMCPのアプリID。値は個人コピーだけに保存")
    parser.add_argument("--apply", action="store_true", help="プレビューした変更を保存")
    parser.add_argument(
        "--update", action="store_true", help="既存個人コピーをバックアップして更新"
    )
    args = parser.parse_args()
    try:
        app_id = normalize_app_id(args.mcp_app_id) if args.mcp_app_id else None
        result = install(
            args.user_dir,
            Path(__file__).resolve().parents[1],
            app_id,
            apply=args.apply,
            update=args.update,
        )
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.exit(1, f"登録を完了できませんでした（{type(exc).__name__}）。{exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("ChatGPTを再起動し、プラグイン一覧の個人marketplaceからインストールしてください。")
    print("クラウドのdotsへの配布・接続テストは別途必要です。MCP設定やトンネルは変更していません。")


if __name__ == "__main__":
    main()
