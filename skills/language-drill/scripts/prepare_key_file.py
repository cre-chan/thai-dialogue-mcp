"""Prepare/check a private key input file without reading or printing its contents."""

from __future__ import annotations

import argparse
import json
import os
import stat
import subprocess
import sys
from pathlib import Path


def check(path: Path, *, require_content=True) -> dict:
    for item, mode in ((path.parent, 0o700), (path, 0o600)):
        info = item.lstat()
        if stat.S_ISLNK(info.st_mode) or info.st_uid != os.getuid():
            raise ValueError("入力先は本人が所有する通常のディレクトリ・ファイルにしてください。")
        if stat.S_IMODE(info.st_mode) != mode:
            raise ValueError("入力先の権限をディレクトリ700・ファイル600にしてください。")
    if not path.is_file() or (require_content and path.stat().st_size == 0):
        raise ValueError("キーをローカルで入力して保存した後、再確認してください。")
    return {
        "file_ready": True,
        "has_content": path.stat().st_size > 0,
        "directory_mode": "700",
        "file_mode": "600",
    }


def prepare(path: Path) -> dict:
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("入力先にシンボリックリンクを使わないでください。")
    if path.exists() and path.stat().st_size > 0:
        raise FileExistsError(
            "既存のキーは上書きしません。再利用するか、専用の別ファイルを選んでください。"
        )
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.parent.stat().st_uid != os.getuid():
        raise ValueError("本人の保存先を選んでください。")
    path.parent.chmod(0o700)
    if not path.exists():
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(descriptor)
    if path.lstat().st_uid != os.getuid() or not path.is_file():
        raise ValueError("本人が所有する通常のファイルを選んでください。")
    path.chmod(0o600)
    return check(path, require_content=False)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="キーの入力先を準備・確認します。キー本文は読みません"
    )
    parser.add_argument("--path", type=Path, required=True)
    parser.add_argument("--check", action="store_true", help="入力後の存在・権限・サイズだけを確認")
    parser.add_argument("--open", action="store_true", help="Macのテキストエディットで入力先を開く")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    path = args.path.expanduser().absolute()
    try:
        result = check(path) if args.check else prepare(path)
        if args.open:
            if sys.platform != "darwin":
                raise ValueError("エディターを開く機能はMacで実行してください。")
            subprocess.run(
                ["/usr/bin/open", "-e", str(path)],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"入力先を確認できませんでした（{type(exc).__name__}）。\n")
    print(
        json.dumps(result, ensure_ascii=False)
        if args.json
        else "キーの入力先を確認しました。本文は表示していません。保存後に--checkで確認してください。"
    )


if __name__ == "__main__":
    main()
