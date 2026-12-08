"""Create a fresh tunnel profile with key references, never secret values or overwrites."""

from __future__ import annotations

import argparse
import json
import shlex
import shutil
import stat
import subprocess
from pathlib import Path

from safe_diagnostics import exception_details, process_details


def profile_command(args: argparse.Namespace, executable: str) -> tuple[list[str], Path]:
    import re

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", args.name):
        raise ValueError("プロファイル名は英数字・ハイフン・アンダースコアで指定してください。")
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,200}", args.tunnel_id):
        raise ValueError("PlatformからコピーしたトンネルIDを指定してください。")
    directory = args.profile_dir.expanduser().resolve()
    profile = directory / f"{args.name}.yaml"
    if profile.exists() or profile.is_symlink():
        raise ValueError("同名プロファイルが存在します。再利用するか、別の名前を指定してください。")
    key = args.key_file.expanduser().resolve()
    if not key.is_file() or key.stat().st_size == 0:
        raise ValueError("空でないローカルの実行用キーファイルが必要です。値は表示しません。")
    if stat.S_IMODE(key.stat().st_mode) & 0o077:
        raise ValueError("キーファイルは所有者だけが読める権限（chmod 600）にしてください。")
    command = [
        executable,
        "init",
        "--profile",
        args.name,
        "--profile-dir",
        str(directory),
        "--tunnel-id",
        args.tunnel_id,
        "--control-plane-api-key-ref",
        f"file:{key}",
        "--health-listen-addr",
        "127.0.0.1:0",
    ]
    project = args.project_dir.expanduser().resolve()
    launcher = project / "scripts/start-mcp.sh"
    if not launcher.is_file() or not (project / ".venv/bin/thai-dialogue-mcp").is_file():
        raise ValueError("対象checkoutのランチャーと仮想環境を先に準備してください。")
    command.extend(
        [
            "--mcp-command",
            shlex.join(
                [
                    "/bin/sh",
                    str(launcher),
                    "--transport",
                    "stdio",
                    "--provider",
                    args.provider or "wayu",
                ]
            ),
        ]
    )
    return command, profile


def main() -> None:
    parser = argparse.ArgumentParser(description="Tunnelプロファイル作成（既定はプレビュー）")
    parser.add_argument("--name", default="thai-dialogue")
    parser.add_argument(
        "--profile-dir", type=Path, default=Path.home() / ".config/thai-dialogue/profiles"
    )
    parser.add_argument("--tunnel-id", required=True)
    parser.add_argument("--key-file", required=True, type=Path)
    parser.add_argument("--project-dir", type=Path, required=True)
    parser.add_argument(
        "--provider",
        choices=["wayu", "vachana", "gemini"],
        help="stdio子プロセスの既定方式（省略時wayu）",
    )
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--json", action="store_true", help="AI解析用の構造化出力")
    args = parser.parse_args()
    try:
        executable = shutil.which("tunnel-client")
        if args.apply and executable is None:
            raise ValueError("tunnel-clientを先にインストールしてください。")
        command, profile = profile_command(args, executable or "tunnel-client")
        if args.json and not args.apply:
            print(
                json.dumps(
                    {"status": "planned", "profile": str(profile), "command": shlex.join(command)},
                    ensure_ascii=False,
                    indent=2,
                ),
                flush=True,
            )
        elif not args.json:
            print(f"作成予定のstdioプロファイル: {profile}", flush=True)
        if args.apply:
            completed = subprocess.run(
                command, capture_output=True, text=True, check=False, timeout=30
            )
            if completed.returncode or not profile.is_file():
                detail = process_details(completed.returncode, completed.stdout, completed.stderr)
                if not completed.returncode:
                    detail["error"] = "profile_not_created"
                print(
                    json.dumps(detail, ensure_ascii=False)
                    if args.json
                    else f"設定を作成できませんでした。原因: {detail['error']}、終了コード: {detail['exit_code']}"
                )
                raise SystemExit(1)
            profile.chmod(0o600)
            print(
                json.dumps({"status": "created", "profile": str(profile)}, ensure_ascii=False)
                if args.json
                else "プロファイルを作成しました。次はdoctorで診断してください。起動・接続は未確認です。"
            )
    except subprocess.TimeoutExpired:
        print(
            json.dumps({"error": "timeout", "stage": "tunnel_init"})
            if args.json
            else "initがタイムアウトしました。プロファイルの有無を確認してから再開してください。"
        )
        raise SystemExit(1) from None
    except OSError as exc:
        detail = exception_details(exc, "tunnel_init" if args.apply else "validation")
        print(
            json.dumps(detail, ensure_ascii=False)
            if args.json
            else f"設定を作成できませんでした。原因: {detail['error']}"
        )
        raise SystemExit(1) from None
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
